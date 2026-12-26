"""Project model selection and explicit OpenAI metadata checks with fake HTTP only."""
import asyncio
from dataclasses import replace
import sqlite3
from uuid import uuid4

import httpx

from aiqa.config import ModelProviderSettings
from aiqa.security.secrets import MemorySecretBackend, build_server_secret_resolver
from ux_support import session, ux_app


def test_saved_model_revision_and_explicit_access_check(ux_app, monkeypatch):
    app, project, db = ux_app
    app.state.settings = replace(app.state.settings, model_provider=ModelProviderSettings(mode="openai"))
    app.state.secret_resolver = build_server_secret_resolver(app.state.settings, backend=MemorySecretBackend())
    sent = []
    responses = [200, 401, 302]
    client_type = httpx.Client

    def respond(request):
        assert request.method == "GET" and str(request.url) == "https://api.openai.com/v1/models/gpt-5-mini"
        assert request.headers["authorization"] == "Bearer synthetic-probe-only"
        sent.append(request.url)
        return httpx.Response(responses.pop(0), headers={"Location": "https://other.invalid"},
                              json={"id": "gpt-5-mini", "object": "model", "info": "untrusted-upstream"})

    def client(**kwargs):
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        return client_type(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as c:
            headers = await session(c, project)
            path = f"/ui/projects/{project}/settings"

            async def post(url, payload):
                return await c.post(url, headers={**headers, "Idempotency-Key": str(uuid4())}, json=payload)

            fields = dict(role="verification", endpoint="https://api.openai.com", model="gpt-5-mini")
            saved = await post(path, {"roles": [dict(fields, mode="replace", key="synthetic-probe-only")]})
            assert saved.status_code == 201, saved.text
            binding = saved.json()["bindings"][0]
            ref = binding["key_ref"]
            assert saved.json()["key_options"][0]["model_key"] is True
            page = await c.get(path)
            assert page.text.count(f'value="{ref["ref_id"]}:1" selected') == 4
            assert 'value="gpt-5-mini" selected' in page.text
            assert "synthetic-probe-only" not in saved.text + page.text
            same = await post(path, {"expected_lock": 1, "roles": [dict(fields, mode="bind_ref", key_ref=ref)]})
            assert same.json()["bindings"][0]["revision_id"] == binding["revision_id"]
            assert sent == []
            check = f'/api/v1/projects/{project}/model-bindings/{binding["binding_id"]}/access-check?revision='
            assert (await post(check + "2", {})).status_code == 409
            assert (await c.post(check + "1", json={})).status_code == 403
            assert sent == []
            for status in (200, 502, 502):
                checked = await post(check + "1", {})
                assert checked.status_code == status, checked.text
                assert "untrusted-upstream" not in checked.text and "synthetic-probe-only" not in checked.text
            assert len(sent) == 3
            with sqlite3.connect(db) as store:
                store.execute("""INSERT INTO secret_refs(project_id,ref_id,revision,name,availability,created_at,actor_id)
                                 VALUES(?,?,2,'rotated','available','2026-12-26',?)""",
                              (project, ref["ref_id"], str(uuid4())))
            rotated = await c.get(path)
            assert rotated.text.count(f'value="{ref["ref_id"]}:1" selected') == 1
            assert f'value="{ref["ref_id"]}:2" selected' not in rotated.text
            assert '이전 버전' in rotated.text
            monkeypatch.setenv("AIQA_AI_DISABLED", "1")
            assert (await post(check + "1", {})).status_code == 409
            assert len(sent) == 3

    asyncio.run(run())
    with sqlite3.connect(db) as connection:
        assert "synthetic-probe-only" not in "\n".join(connection.iterdump())
        assert connection.execute("SELECT COUNT(*) FROM binding_revisions").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM ai_call_audit").fetchone()[0] == 0
