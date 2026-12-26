"""Exercise real app routes and the OpenAI send boundary using only an in-process transport."""
import asyncio
from datetime import datetime, timedelta, timezone
import sqlite3
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest

from aiqa.api.hosted_session import issue_session
from aiqa.models import safety
from aiqa.store.models import Actor
from test_ma02_openai_recording import openai_job, recording, seed, ux_app


def membership(db, project, actor, role):
    db.execute("INSERT INTO project_memberships VALUES(?,?,?,?,NULL)",
               (str(project), str(actor), role, datetime.now(timezone.utc).isoformat()))


def test_role_boundaries_and_stale_or_replayed_switch(ux_app):
    app, project, path = ux_app
    base = f"/api/v1/projects/{project}"
    page = f"/ui/projects/{project}/settings"
    url = base + "/ai-safety"
    origin = "http://127.0.0.1"

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as client:
            for role in ("viewer", "operator", "admin"):
                actor = Actor(uuid4(), UUID(project), False)
                with sqlite3.connect(path) as db:
                    membership(db, project, actor.actor_id, role)
                    session = issue_session(db, actor, origin, datetime.now(timezone.utc))
                client.cookies.set("aiqa_session", str(session.session_id))
                headers = {"Origin": origin, "X-CSRF-Token": session.csrf_token, "Idempotency-Key": str(uuid4())}
                html = await client.get(page)
                assert html.status_code == 200, html.text
                assert ("data-ai-toggle" in html.text) == (role == "admin")
                assert ("data-check-binding" in html.text) == (role == "admin")
                assert (await client.get(base + "/secret-refs")).status_code == (200 if role == "admin" else 403)
                if role == "viewer":
                    assert (await client.post(base + "/jobs", headers=headers, json={"purpose": "recording"})).status_code == 403
                    sample = {"case_id": str(uuid4()), "input_case_version_id": str(uuid4())}
                    assert (await client.post(base + "/recordings", headers=headers, json=sample)).status_code == 403
                if role != "admin":
                    for route in (page, base + "/model-bindings", base + "/secret-refs",
                                  "/api/v1/model-bindings", f"/api/v1/model-bindings/{uuid4()}/checks?project_id={project}"):
                        result = await client.post(route, json={"project_id": project}, headers=headers)
                        assert result.status_code == 403, (route, result.text)
                    assert (await client.get(page + "/ai-safety")).status_code == 403
                body = {"paused": True, "revision": 0}
                response = await client.put(url, headers=headers, json=body)
                if role != "admin":
                    assert response.status_code == 403
                    continue
                assert response.status_code == 200, response.text
                assert response.json() == {"paused": True, "revision": 1}
                blocked = await client.post(base + "/jobs", headers=headers, json={"purpose": "recording"})
                assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ai_paused"
                assert (await client.put(url, headers=headers, json=body)).headers["Idempotency-Replayed"] == "true"
                fragment = await client.get(page + "/ai-safety")
                assert "AI 호출 재개" in fragment.text and str(actor.actor_id) in fragment.text
                resume = {"paused": False, "revision": 0}
                fresh = dict(headers, **{"Idempotency-Key": str(uuid4())})
                assert (await client.put(url, headers=fresh, json=resume)).status_code == 409
                resume["revision"] = 1
                assert (await client.put(url, headers=fresh, json=resume)).status_code == 200
                with sqlite3.connect(path) as db:
                    db.execute("UPDATE project_memberships SET role='operator' WHERE actor_id=?", (str(actor.actor_id),))
                    assert db.execute("SELECT count(*) FROM ai_call_audit").fetchone()[0] == 2
                assert (await client.put(url, headers=headers, json=body)).status_code == 403
    asyncio.run(run())


@pytest.mark.parametrize("cause,status", [("pause", 503), ("global", 503), ("viewer", 403)])
def test_last_moment_block_is_free(openai_job, monkeypatch, cause, status):
    f = openai_job
    client = httpx.Client

    def prepare(*args, **kwargs):
        if kwargs.get("transport") is f["openai_transport"]:
            with sqlite3.connect(f["database"]) as db:
                actor = db.execute("SELECT actor_id FROM job_receipts WHERE job_id=?", (f["job"]["job_id"],)).fetchone()[0]
                if cause == "pause":
                    assert safety.set_paused(db, f["project"], actor, 0, True)
                elif cause == "viewer":
                    membership(db, f["project"], actor, "viewer")
                else:
                    monkeypatch.setenv("AIQA_AI_DISABLED", "1")
        return client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", prepare)
    reply = seed.post(f)
    assert reply.status_code == status, reply.text
    assert reply.json()["error"]["provider_dispatched"] is False
    assert not f["openai_sent"]
    with sqlite3.connect(f["database"]) as db:
        assert db.execute("SELECT SUM(charged) FROM model_request_receipts").fetchone()[0] == 0


def test_cost_is_attributed_to_job_actor_once_without_prompt_or_key(openai_job, monkeypatch):
    f = openai_job
    monkeypatch.setenv("AIQA_MODEL_RATES_USD", '{"gpt-6-luna":{"input":4,"cached":2,"output":10}}')
    assert seed.post(f).status_code == 200
    assert seed.post(f).json()["replayed"]
    with sqlite3.connect(f["database"]) as db:
        actor = db.execute("SELECT actor_id FROM job_receipts WHERE job_id=?", (f["job"]["job_id"],)).fetchone()[0]
        assert actor != f["payload"]["actor_id"]
        assert db.execute("SELECT actor_id,outcome,input_tokens,cached_tokens,output_tokens,estimated_usd FROM ai_call_audit").fetchall() == [
            (actor, "success", 100, 50, 20, "0.0005")]
        dump = str(db.execute("SELECT * FROM ai_call_audit").fetchall())
        assert "synthetic-RX98-private" not in dump and "objective:" not in dump and "finish()" not in dump


def test_paused_recording_cannot_reserve_a_device(recording):
    with sqlite3.connect(recording["database"]) as db:
        assert safety.set_paused(db, recording["project"], uuid4(), 0, True)
    result = seed.start(recording)
    assert result.status_code == 422 and "AI 호출이 중지" in result.text
    with sqlite3.connect(recording["database"]) as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_bursts_alert_without_blocking_users_or_project(ux_app, monkeypatch):
    app, project, path = ux_app
    actors = [uuid4() for _ in range(3)]
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(safety, "_now", lambda: now)
    with sqlite3.connect(path) as db:
        for actor in actors:
            membership(db, project, actor, "operator")

    def send(actor):
        store = app.state.open_store()
        try:
            item = SimpleNamespace(role="healing", call_id=uuid4())
            guard = safety.DispatchAudit(store, project, actor, item, "test")
            guard.start()
            guard.finish()
        finally:
            store.close()

    for actor in actors:
        for _ in range(15):
            send(actor)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM ai_call_audit WHERE outcome='failed'").fetchone()[0] == 45
        assert db.execute("SELECT COUNT(*) FROM ai_call_audit WHERE alert='burst'").fetchone()[0] == 4
        assert db.execute("SELECT 1 FROM ai_call_audit WHERE alert='failures'").fetchone()
        assert safety.dashboard(db, project)["alerts"]
        now += timedelta(minutes=16)
        assert not safety.dashboard(db, project)["alerts"]
