"""A later unsent locator failure can reserve one server-owned healing episode."""
import json
import sqlite3
from datetime import datetime, timezone
from uuid import UUID, uuid4

from aiqa.healing.claim_reservation import reserve_claimed_healing, reserve_claimed_healing_http
from aiqa.store.healing import HealingRejected
from aiqa.store.models import WorkerScope
from aiqa.store.queue import claim_with_receipt
from test_rx86_healing_execution import healing_execution, healing_metadata, ux_app
from test_rx94_healing_claim import admitted_healing


def _claimed(f):
    from aiqa.store.database import migrate_store
    store = f["app"].state.open_store()
    try:
        migrate_store(store)
    finally:
        store.close()
    with sqlite3.connect(f["database"]) as db:
        db.execute("PRAGMA foreign_keys=ON")
        token = db.execute("SELECT token_id FROM worker_tokens LIMIT 1").fetchone()[0]
        worker = WorkerScope("worker-w2002", (UUID(f["project"]),), ("regression",), token)
        lease = claim_with_receipt(db, worker, datetime.now(timezone.utc), request_key="episode-claim", project_id=f["project"])
        assert lease is not None
        run, case, version = db.execute(
            "SELECT case_run_id, case_id, case_version_id FROM case_runs WHERE case_run_id=(SELECT case_run_id FROM jobs WHERE job_id=?)",
            (str(lease.job_id),),
        ).fetchone()
        limits = json.loads(db.execute("SELECT limits FROM jobs WHERE job_id=?", (str(lease.job_id),)).fetchone()[0])
        approval = db.execute("SELECT current_approval_id FROM automation_cases WHERE project_id=?", (f["project"],)).fetchall()
        package = db.execute("SELECT body_hash FROM replay_packages WHERE package_id=?", (limits["replay_package_id"],)).fetchone()[0]
    return worker, lease, run, case, version, limits, approval, package


def _action(db, f, lease, case, version, seq, state, journal):
    action = str(uuid4())
    db.execute(
        """INSERT INTO actions(project_id,attempt_id,action_seq,step_id,action_id,proposal_hash,dispatch_state,case_id,case_version_id,outcome_known)
           VALUES(?,?,?,?,?,'hash',?,?,?,?)""",
        (f["project"], str(lease.attempt_id), seq, "s"+str(seq), action, state, case, version, 1 if state == "observed" else 0),
    )
    for index, name in enumerate(journal, 1):
        db.execute(
            """INSERT INTO dispatch_journal(project_id,attempt_id,action_seq,entry_seq,dispatch_state,recorded_at)
               VALUES(?,?,?,?,?,?)""",
            (f["project"], str(lease.attempt_id), seq, index, name, "2026-11-19T00:00:00+00:00"),
        )
    return action


def test_prior_dispatch_still_allows_one_unsent_episode(admitted_healing):
    f = admitted_healing
    worker, lease, run, case, version, limits, approval, package = _claimed(f)
    forged = str(uuid4())
    with sqlite3.connect(f["database"]) as db:
        db.execute("PRAGMA foreign_keys=ON")
        _action(db, f, lease, case, version, 1, "observed", ("planned", "dispatch_started", "acknowledged", "observed"))
        failed = _action(db, f, lease, case, version, 2, "lookup_failed", ("planned", "lookup_failed"))
        first = reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="target_not_found", request_key="locator", now=datetime.now(timezone.utc))
        again = reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="target_not_found", request_key="locator", now=datetime.now(timezone.utc))
        other = reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="layout_shift", request_key="other", now=datetime.now(timezone.utc))
        stored = db.execute("SELECT action_id, reserved_calls, reserved_seconds FROM healing_reservations").fetchone()
        episodes = db.execute("SELECT COUNT(*) FROM healing_episodes").fetchone()[0]
        assert db.execute("SELECT current_approval_id FROM automation_cases WHERE project_id=?", (f["project"],)).fetchall() == approval
        assert db.execute("SELECT body_hash FROM replay_packages WHERE package_id=?", (limits["replay_package_id"],)).fetchone()[0] == package
    store = f["app"].state.open_store()
    try:
        status, body = reserve_claimed_healing_http(store, worker, {"project_id": f["project"], "job_id": str(lease.job_id), "attempt_id": str(lease.attempt_id), "action_id": failed, "reason": "target_not_found", "request_key": "locator", "episode_id": forged, "allowed": True})
    finally:
        store.close()
    assert first.eligible is True and first.replayed is False
    assert 1 <= first.reserved_calls <= 2 and 1 <= first.reserved_seconds <= 30
    assert again.replayed is True and again.episode_id == first.episode_id
    assert other.episode_id == first.episode_id and episodes == 1
    assert stored == (failed, first.reserved_calls, first.reserved_seconds)
    assert status == 200 and body["episode_id"] == str(first.episode_id) and body["episode_id"] != forged and body["replayed"] is True


def test_sent_or_unknown_action_does_not_receive_an_episode(admitted_healing):
    f = admitted_healing
    worker, lease, run, case, version, limits, approval, package = _claimed(f)
    with sqlite3.connect(f["database"]) as db:
        db.execute("PRAGMA foreign_keys=ON")
        sent = _action(db, f, lease, case, version, 1, "dispatch_started", ("planned", "dispatch_started"))
        receipt = reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(sent), reason="target_not_found", request_key="sent", now=datetime.now(timezone.utc))
        assert receipt.eligible is False and receipt.episode_id is None
        assert db.execute("SELECT COUNT(*) FROM healing_episodes").fetchone()[0] == 0


def test_authoring_role_and_cancellation_do_not_grant_an_episode(admitted_healing):
    f = admitted_healing
    worker, lease, run, case, version, limits, approval, package = _claimed(f)
    with sqlite3.connect(f["database"]) as db:
        db.execute("PRAGMA foreign_keys=ON")
        failed = _action(db, f, lease, case, version, 1, "lookup_failed", ("lookup_failed",))
        limits["healing_binding"]["role"] = "authoring"
        db.execute("UPDATE jobs SET limits=? WHERE job_id=?", (json.dumps(limits), str(lease.job_id)))
        try:
            reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="target_not_found", request_key="author", now=datetime.now(timezone.utc))
            raised = False
        except HealingRejected:
            raised = True
        assert raised is True and db.execute("SELECT COUNT(*) FROM healing_episodes").fetchone()[0] == 0
        limits["healing_binding"]["role"] = "healing"
        db.execute("UPDATE jobs SET limits=? WHERE job_id=?", (json.dumps(limits), str(lease.job_id)))
        db.execute(
            """INSERT INTO job_cancellations(project_id,actor_id,request_key,job_id,expected_state,body_hash,status_after,requested_at,runner_stopped,cleanup_completed)
               VALUES(?,?,?,?, 'preparing','hash','cancelled','2026-11-19T00:00:00+00:00',0,0)""",
            (f["project"], str(uuid4()), "cancel", str(lease.job_id)),
        )
        try:
            reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="target_not_found", request_key="cancelled", now=datetime.now(timezone.utc))
            cancelled = False
        except HealingRejected:
            cancelled = True
        assert cancelled is True and db.execute("SELECT COUNT(*) FROM healing_episodes").fetchone()[0] == 0


def test_existing_violation_stays_failed_and_blocks_the_episode(admitted_healing):
    f = admitted_healing
    worker, lease, run, case, version, limits, approval, package = _claimed(f)
    with sqlite3.connect(f["database"]) as db:
        db.execute("PRAGMA foreign_keys=ON")
        failed = _action(db, f, lease, case, version, 1, "lookup_failed", ("lookup_failed",))
        db.execute(
            """INSERT INTO check_results(project_id,attempt_id,action_id,check_id,status,method,expected_snapshot,sanitized_observed,reason,artifact_refs,observed_at)
               VALUES(?,?,?,'c1','violated','deterministic','mouse','','text_mismatch','[]','2026-11-19T00:00:00+00:00')""",
            (f["project"], str(lease.attempt_id), failed),
        )
        try:
            reserve_claimed_healing(db, worker, project_id=lease.project_id, job_id=lease.job_id, attempt_id=lease.attempt_id, action_id=UUID(failed), reason="ambiguous", request_key="fail", now=datetime.now(timezone.utc))
            raised = False
        except HealingRejected:
            raised = True
        assert raised is True
        assert db.execute("SELECT status, expected_snapshot FROM check_results").fetchone() == ("violated", "mouse")
        assert db.execute("SELECT COUNT(*) FROM healing_episodes").fetchone()[0] == 0
        assert db.execute("SELECT current_approval_id FROM automation_cases WHERE project_id=?", (f["project"],)).fetchall() == approval


def test_registered_worker_reserves_only_same_attempt_unsent_replay(admitted_healing):
    import asyncio
    import httpx
    import pytest
    from aiqa.api.auth import bound_auth_store, enroll_worker
    from aiqa.config import WorkerClientSettings
    from aiqa.store.models import Actor
    from aiqa.worker.http_client import WorkerHttpClient, WorkerHttpError
    from aiqa.worker.healing_episode import ClaimedEpisode

    f = admitted_healing
    store = f["app"].state.open_store()
    try:
        with bound_auth_store(store):
            token = enroll_worker(Actor(uuid4(), UUID(f["project"]), True), "worker-w2002", "regression")
    finally:
        store.close()

    async def post(path, payload, headers):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]),
                                     base_url="http://127.0.0.1") as client:
            return await client.post(path, json=payload, headers=headers)

    auth = {"Authorization": "Bearer " + token}
    response = asyncio.run(post("/api/v1/worker/claims", {"project_id": f["project"], "boot_id": "fixture-boot",
        "now": datetime.now(timezone.utc).isoformat()}, {**auth, "Idempotency-Key": "claim-locator"}))
    assert response.status_code == 200, response.text
    claim = response.json()
    attempt = claim["attempt_id"]
    action = f"replay-{attempt}-2"
    with sqlite3.connect(f["database"]) as db:
        case, version = db.execute("SELECT case_id, case_version_id FROM case_runs WHERE case_run_id="
                                  "(SELECT case_run_id FROM jobs WHERE job_id=?)", (claim["job_id"],)).fetchone()
        from aiqa.store.evidence import _ensure_recording_action
        for identity, state in [(action, "lookup_failed"), (f"replay-{attempt}-1", "observed")]:
            _ensure_recording_action(db, project_id=f["project"], attempt_id=attempt, action_id=identity,
                                     case_id=case, case_version_id=version, disposition=state)

    def serve(request):
        assert request.url.path == "/api/v1/worker/healing-episodes"
        assert request.extensions["timeout"]["read"] <= 2
        result = asyncio.run(post(request.url.path, json.loads(request.content),
                                {"Authorization": request.headers["Authorization"],
                                 "Idempotency-Key": request.headers["Idempotency-Key"]}))
        return httpx.Response(result.status_code, content=result.content)

    args = dict(reason="target_not_found", timeout=2.0, max_calls=1)
    transport = httpx.MockTransport(serve)
    with WorkerHttpClient(WorkerClientSettings("https://management.test", "bad"), transport=transport) as bad:
        with pytest.raises(WorkerHttpError) as denied:
            ClaimedEpisode(bad, claim).reserve(action_id=action, **args)
        assert denied.value.status_code == 401
    with WorkerHttpClient(WorkerClientSettings("https://management.test", token), transport=transport) as http:
        with pytest.raises(ValueError):
            ClaimedEpisode(http, claim).reserve(action_id=f"replay-{uuid4()}-2", **args)
        with pytest.raises(WorkerHttpError) as missing:
            ClaimedEpisode(http, claim).reserve(action_id=f"replay-{attempt}-3", **args)
        assert missing.value.status_code == 403
        assert not ClaimedEpisode(http, claim).reserve(action_id=f"replay-{attempt}-1", **args).eligible
        client = ClaimedEpisode(http, claim)
        grant = client.reserve(action_id=action, **args)
        assert grant.eligible and grant.episode_id and grant.reserved_seconds == 2 and grant.reserved_calls == 1
        with pytest.raises(ValueError):
            client.reserve(action_id=action, **args)
        duplicate = ClaimedEpisode(http, claim).reserve(action_id=action, **args)
        assert not duplicate.eligible and duplicate.replayed and not duplicate.episode_id
    with sqlite3.connect(f["database"]) as db:
        assert db.execute("SELECT action_id FROM healing_reservations").fetchall() == [(action,)]
