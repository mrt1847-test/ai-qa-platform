from uuid import uuid4

import pytest

from aiqa.domain.hashing import canonical_hash
from test_rx_34 import _claim as android_claim, _replay
from test_rx88_web_policy import _claim as web_claim, _handler, ORIGIN


def _job(platform, slot, recorded, new_value):
    from aiqa.domain.row_inputs import bind_columns

    job = android_claim(purpose='regression') if platform == 'android' else web_claim()
    job.update(project_id=str(uuid4()), job_id=str(uuid4()), generation=1)
    snapshot = job["snapshot"]
    case, version, env, data, package, owner = (str(uuid4()) for _ in range(6))
    digest = snapshot.get("replay_package_hash", snapshot.get("digest"))
    inputs = bind_columns({"variables": {f"row_input_{slot}_product_id": recorded}},
                          {"product_id": new_value}, approved=True)
    pin = dict(case_id=case, environment_revision_id=env, dataset_version_id=data, row_id="r1",
               content_hash="dataset", account_expires_at=None, secret_ref=None,
               inputs_hash=canonical_hash({"inputs": inputs}, "canon-json-v1"))
    snap = dict(case_version_id=version, manifest_hash='case', dataset_version_id=data,
                environment_revision_id=env, dataset_pin_hash=canonical_hash(pin, "canon-json-v1"))
    limits = dict(execution_snapshot=snap, dataset_pin=pin, dataset_version_id=data, environment_revision_id=env)
    snapshot.update(job_id=job["job_id"], attempt_id=job["attempt_id"], limits=limits,
                    revision_ref="case_run:" + owner, replay_package_id=package, replay_package_hash=digest)
    context = dict(schema="case-context-v1", project_id=job["project_id"], job_id=job["job_id"],
                   attempt_id=job["attempt_id"], generation=1, purpose="regression", owner_kind="ITEM",
                   owner_id=owner, case_id=case, case_version_id=version, content_hash="case",
                   verification_digest="verify", replay_package_id=package, replay_package_hash=digest,
                   replay_compiler_ref="v1", objective="", preconditions=[], steps=[], final_expected=[],
                   path_policy={"must_use": [], "forbidden": []}, secret_refs={}, target_secret_refs={},
                   target={"kind": platform, "android_package": "org.shop.dev" if platform=="android" else ""},
                   verification=[], row_inputs=inputs)
    context["context_hash"] = canonical_hash(context, "canon-json-v1")
    snapshot["case_context"] = context
    return job


def test_only_explicit_safe_bound_values():
    from aiqa.domain.row_inputs import bind_columns
    for key, values, approved in [
        ("row_input_1_product", {}, True), ("row_input_1_product", {"product": "go();"}, True),
        ("row_input_1_product", {"product": "A"}, False), ("row_input_2_password", {"password": "P1"}, True),
        ("row_input_0_product", {"product": "A"}, True)]:
        with pytest.raises(ValueError):
            bind_columns({"variables": {key: "A"}}, values, approved=approved)
    assert not bind_columns({"variables": {"product": "A"}}, {"product":"B"}, approved=True)


def test_android_text_only_and_no_carryover_on_cancel(tmp_path):
    handler, calls = _replay(tmp_path)
    handler.context.approved_plan = "type('P0')"
    first = _job("android", 1, "P0", "P1")
    first["snapshot"]["cancel_requested"] = True
    assert not handler.handle(first).actions
    assert handler.handle(_job("android", 1, "P0", "P2")).actions == 1
    assert len(calls) == 1 and calls[0][-1] == "P2"
    assert handler.context.approved_plan == "type('P0')" and not handler.authoring_calls_seen
    assert not handler.handle(_job("android", 1, "wrong", "P3")).actions
    assert not handler.handle(_job("android", 2, "P0", "P4")).actions
    assert len(calls) == 1
    assert "P2" not in str(handler._active_claim)


def test_web_fresh_session_and_failed_row_does_not_leak(tmp_path):
    from aiqa.environments.web_browser import TrustedBrowserSession
    from aiqa.adapters.cuawright_web import local_web_fixture
    handler = _handler(tmp_path)
    sessions, seen = [], []
    def factory():
        page = TrustedBrowserSession.open(origin=ORIGIN, html=local_web_fixture(origin=ORIGIN).page_html)
        sessions.append(page)
        run = page.as_runner()
        def capture(action):
            seen.append((action.type, action.value))
            return run(action)
        page.as_runner = lambda: capture
        return page
    handler.context.row_session_factory = factory
    damaged = _job("web", 2, "ada", "P1")
    damaged["snapshot"]["case_context"]["row_inputs"] = []
    assert not handler.handle(damaged).actions and not sessions
    for value in ("P2", "P3"):
        result = handler.handle(_job("web", 2, "ada", value))
        assert result.actions == 2, handler.stopped_reason
        assert sessions[-1].public_view()['closed']
    assert len(sessions)==2 and sessions[0] is not sessions[1]
    assert [value for kind,value in seen if kind=="fill"] == ["P2","P3"]
    assert handler.actor_ai_calls == 0


def test_shared_worker_closes_failed_android_row_before_next(tmp_path):
    from contextlib import contextmanager
    handler, calls = _replay(tmp_path)
    handler.context.approved_plan = "type('P0')"
    events = []
    @contextmanager
    def session(attempt):
        events.append(("begin", attempt))
        try:
            yield True
        finally:
            events.append(("end", attempt))

    first, second = [_job("android", 1, "P0", name) for name in ("P1", "P2")]
    handler.context.row_session_factory = session
    handler.context.prepare_device = lambda: (_ for _ in ()).throw(RuntimeError("unavailable"))
    assert not handler.handle(first).actions
    handler.context.prepare_device = None
    assert handler.handle(second).actions == 1
    assert events == [(event, job["attempt_id"]) for job in (first, second) for event in ("begin", "end")]
    assert len(calls) == 1 and calls[0][-1] == "P2"
    handler.context.row_session_factory = None
    handler.context.live_capture = lambda: pytest.fail("must not capture without isolation")
    assert not handler.handle(_job("android", 1, "P0", "P3")).actions
    assert handler.stopped_reason == "row_isolation_unavailable"


def _isolated_avd(log, *, avd='AOS16', broken_at=None, offline_first=False):
    from types import SimpleNamespace
    from aiqa.worker.android_rows import AvdRowSessions
    def adb(command, **kwargs):
        args = tuple(command[3:])
        log.append(args)
        if args == ('emu', 'avd', 'name'):
            out = avd + '\r\r\nOK'
        elif args == ('emu', 'avd', 'snapshot', 'load', 'aiqa_rows_AOS16'):
            out = 'OK' if log.count(args) != broken_at else 'KO: missing'
        elif args == ('emu', 'avd', 'snapshot', 'get'):
            out = 'aiqa_rows_AOS16\nOK'
        elif args == ('shell', 'getprop', 'sys.boot_completed'):
            if offline_first and log.count(args) == 1:
                return SimpleNamespace(returncode=1, stdout=b'', stderr=b'adb.exe: device offline')
            out = '1'
        else:
            pytest.fail(str(args))
        return SimpleNamespace(returncode=0, stdout=out.encode())
    return AvdRowSessions('adb', 'emulator-5554', 'AOS16', 'aiqa_rows_AOS16', run=adb)


def test_dedicated_avd_restore_before_and_after_each_row(tmp_path):
    handler, calls = _replay(tmp_path)
    handler.context.approved_plan = "type('P0')"
    log = []
    handler.context.row_session_factory = _isolated_avd(log, offline_first=True)
    for value in ('P1', 'P2'):
        assert handler.handle(_job('android', 1, 'P0', value)).actions == 1
    assert [c[-1] for c in calls] == ['P1', 'P2']
    assert len([c for c in log if 'load' in c]) == 4


def test_avd_restore_fails_closed_and_keeps_action_evidence(tmp_path):
    from aiqa.worker.android_rows import AvdRowSessions
    handler, calls = _replay(tmp_path)
    handler.context.approved_plan = "type('P0')"
    for serial, baseline in [('phone', 'aiqa_rows_AOS16'), ('emulator-5554', 'default_boot')]:
        with pytest.raises(ValueError):
            AvdRowSessions('adb', serial, 'AOS16', baseline)
    log = []
    handler.context.row_session_factory = _isolated_avd(log, avd='other')
    assert not handler.handle(_job('android', 1, 'P0', 'P1')).actions
    assert not calls and not any('load' in c for c in log)
    handler.context.row_session_factory = _isolated_avd(log, broken_at=2)
    result = handler.handle(_job('android', 1, 'P0', 'P2'))
    assert result.actions == 1 and result.cleanup_failed and result.outcome == 'error'
    assert not handler.handle(_job('android', 1, 'P0', 'P3')).actions
    assert len(calls) == 1
