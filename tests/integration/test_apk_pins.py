"""APK identity at registration, admission, dispatch and cache reuse."""
import asyncio
import json
import os
from uuid import UUID, uuid4

import httpx
import pytest

from aiqa.environments.app_builds import AdbInstallDriver, ApkInspectionSpec, inspect_apk, register_app_build
from aiqa.worker.android_jobs import http_apk_provider
from test_rx_74 import _apk_bytes
from test_rx_75 import ADB, PACKAGE, SERIAL, FakeAdb, FakeClient, _build, _claim, _digest, _handler, _payload, _done
from test_replay_visual_evaluations import visual_job, recorded, ux_app
from ux_support import session


@pytest.mark.parametrize("prefix", ["Signer #1", "V2 Signer:"])
def test_signed_build_metadata(prefix, monkeypatch):
    body = _apk_bytes()
    def run(args, **kw):
        if "badging" in args:
            return _done(0, b"package: name='com.example.app' versionCode='42' versionName='1.2'")
        assert "--print-certs" in args
        return _done(0, (prefix + " certificate SHA-256 digest: " + "A"*64).encode())
    monkeypatch.setattr("shutil.which", lambda tool: tool)
    monkeypatch.setattr("subprocess.run", run)
    build = inspect_apk(ApkInspectionSpec(uuid4(), "demo.apk", body, len(body)), "aapt")
    assert build.ready and build.version_code == "42" and build.signer_sha256 == "a"*64


def test_cache_and_installed_identity(tmp_path):
    body = b"requested"
    client = FakeClient(body)
    build = _build(_digest(body))
    device = FakeAdb()
    driver = AdbInstallDriver(ADB, SERIAL, run=device)
    fetch = http_apk_provider(client, tmp_path)
    handler = _handler(driver, fetch, build)
    project = uuid4()
    def run(policy):
        return _payload(handler.handle(_claim(project, build, policy=policy)))
    assert run("install_if_needed")["ready"]
    path = next(tmp_path.glob("*.apk"))
    path.unlink()
    assert run("install_if_needed")["reason"] == "already_installed"
    assert client.fetches == 1 and not path.exists()
    device.sha = "a"*64
    for policy in ("use_installed", "clear"):
        assert run(policy)["reason"] == "build_mismatch"
    assert driver.reset_calls == 0
    assert run("install_if_needed")["ready"] and client.fetches == 2
    expired = tmp_path / ("a"*64 + ".apk")
    expired.write_bytes(b"expired")
    os.utime(expired, (1, 1))
    assert run("force_reinstall")["ready"] and client.fetches == 2 and not expired.exists()
    path.write_bytes(b"tamper")
    assert run("force_reinstall")["ready"] and client.fetches == 3
    assert path.read_bytes() == body


def test_query_failure_or_wrong_serial_cannot_trigger_install(tmp_path):
    from aiqa.worker.android_jobs import resolve_android_claim_target
    device, client = FakeAdb(list_ok=False), FakeClient(b"test")
    build = _build(_digest(client.body))
    handler = _handler(AdbInstallDriver(ADB, SERIAL, run=device), http_apk_provider(client, tmp_path), build)
    claim = _claim(uuid4(), build, policy="install_if_needed")
    assert _payload(handler.handle(claim))["reason"] == "build_unverified"
    claim["physical_key_id"] = str(uuid4())
    claim["snapshot"]["serial"] = "other-device"
    bound = resolve_android_claim_target(claim, registered_serial=SERIAL,
                                         registered_physical_key_id=claim["physical_key_id"])
    assert bound["snapshot"]["serial"] == "other-device"
    assert handler.handle(bound).outcome == "error"
    assert device.mutating() == [] and client.fetches == 0


def test_changed_build_at_end_cannot_complete(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from aiqa.worker.android_prepare import AppPreparationFailed
    from aiqa.worker.android_replay import HandlerResult
    from test_assertion_readiness_runtime import loading_handler
    handler, _, _, _, job = loading_handler(tmp_path, monkeypatch)
    job["snapshot"]["limits"] = {"build_id": str(uuid4())}

    def complete(claim, sessions):
        handler._case_context = SimpleNamespace(target=SimpleNamespace(android_package=PACKAGE), to_document=dict)
        return HandlerResult(actions=1, outcome="completed", evidence_complete=True, ambiguous_dispatch=False)

    def changed(claim, package):
        raise AppPreparationFailed("build_mismatch")
    monkeypatch.setattr(handler, "_handle", complete)
    monkeypatch.setattr(handler, "_replay_gate", lambda *args, **kwargs: None)
    handler.context.target_preparer = SimpleNamespace(verify_build=changed)
    result = handler.handle(job)
    assert result.outcome == "error" and not result.evidence_complete
    assert result.diagnostics["stop"] == "build_mismatch"


def test_post_install_must_match_even_when_adb_says_success(tmp_path):
    fake = FakeAdb()
    def wrong(argv, **kwargs):
        response = fake(argv, **kwargs)
        fake.sha = "1"*64
        return response
    driver = AdbInstallDriver(ADB, SERIAL, run=wrong)
    build = _build(_digest(b"demo"))
    handler = _handler(driver, http_apk_provider(FakeClient(b"demo"), tmp_path), build)
    result = handler.handle(_claim(uuid4(), build))
    assert result.outcome == "error" and _payload(result)["reason"] == "build_mismatch"
    assert not driver.installed


def test_new_build_frozen_per_execution_without_editing_version(visual_job):
    from acceptance.test_w17 import _selection
    f = visual_job
    project = str(f["project"])
    snapshot = f["job"]["snapshot"]
    limits = snapshot["limits"]
    version = snapshot["case_context"]["case_version_id"]
    selection = _selection(version, limits["environment_revision_id"], limits["resource_id"], False)
    store = f["store"]
    with store.transaction() as c:
        def register(marker, package=PACKAGE):
            data = _apk_bytes(marker)
            _, b = register_app_build(ApkInspectionSpec(UUID(project), "demo.apk", data, len(data)),
                tool_path="fixture-meta", connection=c, artifacts_dir=store.config.artifacts_dir)
            c.execute("UPDATE app_builds SET package_name=? WHERE build_id=?", (package, str(b.build_id)))
            c.execute("UPDATE app_build_identities SET version_code='42', signer_sha256=? WHERE build_id=?",
                      ("a"*64, str(b.build_id)))
            return b
        a, b, other = register(b"one"), register(b"two"), register(b"foreign", "com.other.app")
        from aiqa.domain.android_builds import resolve_build_pin, BuildUnavailable
        from aiqa.domain.versions import parse_case_settings
        settings = parse_case_settings(dict(wizard=True, resource_id=limits["resource_id"], target_kind="android",
            android_package=PACKAGE, build_id=str(a.build_id)), UUID(project)).document
        settings = dict(settings, target_kind="android")
        assert resolve_build_pin(c, project, settings)["build_hash"] == a.content_hash
        assert resolve_build_pin(c, project, settings, str(b.build_id))["build_hash"] == b.content_hash
        c.execute("UPDATE app_build_identities SET signer_sha256=? WHERE build_id=?", ("b"*64, str(a.build_id)))
        with pytest.raises(BuildUnavailable, match="서명"):
            resolve_build_pin(c, project, settings, str(b.build_id))
        before = c.execute("SELECT settings_json,content_hash FROM case_versions WHERE version_id=?", (version,)).fetchone()
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]),base_url="http://127.0.0.1") as client:
            headers = await session(client, project)
            base = f"/api/v1/projects/{project}"
            async def preview(build):
                response = await client.post(base+"/execution-previews",headers=headers,
                    json={**selection,"build_id":str(build.build_id)})
                assert response.status_code == 200, response.text
                return response.json()
            assert not (await preview(other))["ready"]
            frozen = await preview(b)
            assert frozen["ready"], frozen["blockers"]
            assert frozen["preview_hash"] != (await preview(a))["preview_hash"]
            case_id = snapshot["case_context"]["case_id"]
            page = await client.get(f"/ui/projects/{project}/cases/{case_id}/execution-setup")
            assert page.status_code == 200 and str(b.build_id) in page.text
            body = {**selection, "preview_hash":frozen["preview_hash"], "items":frozen["resolved_items"]}
            body.pop("selection")
            for build, expected in ((a,409),(b,201)):
                result = await client.post(base+"/executions",headers={**headers,"Idempotency-Key":str(build.build_id)},
                    json={**body,"build_id":str(build.build_id)})
                assert result.status_code == expected, result.text
    asyncio.run(run())
    with store.transaction() as c:
        pins = [json.loads(raw) for raw, in c.execute("SELECT limits FROM jobs WHERE purpose='trial'")]
        assert any(p.get("build_hash")==b.content_hash and p.get("build_id")==str(b.build_id)
                   and p.get("build_version_code")=="42" for p in pins)
        assert before == c.execute("SELECT settings_json,content_hash FROM case_versions WHERE version_id=?", (version,)).fetchone()
