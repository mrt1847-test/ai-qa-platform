"""CI boundary with a real temporary store, frozen Android package and worker claims."""
import asyncio
import hashlib
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest

from acceptance.test_w20 import _approval
from aiqa.api.auth import bound_auth_store, enroll_worker
from aiqa.environments import app_builds
from tests.integration.test_hs2_postgres import pg_store
from test_rx87_check_bindings import recorded, save
from test_rx_74 import _apk_bytes
from test_rx_75 import SERIAL
from ux_support import ux_app
from worker_presence_support import seed_inventory, seed_presence, seed_resource_alias

PATH = "/api/v1/ci/runs"


def ci_profile(f, token):
    return dict(token_sha256=hashlib.sha256(token.encode()).hexdigest(),
                project_id=f["pid"], suite_version_id=f["suite_version"],
                resource_id=f["resource"], signer_sha256="a"*64)


def test_external_ci_token_isolates_projects_and_retries(ci, monkeypatch):
    token, other = uuid4().hex, uuid4().hex
    first = ci_profile(ci, token)
    second = dict(ci_profile(ci, other), project_id=str(uuid4()))
    monkeypatch.setenv("AIQA_CI_SCOPES_JSON", json.dumps([second, first]))
    assert request(ci).status_code == 401  # no legacy fallback
    headers = dict(ci["headers"], Authorization="Bearer "+token)
    headers.pop("X-GitHub-Run-ID")
    headers["X-CI-Run-ID"] = "pipeline:release-42.7"
    f = dict(ci, headers=headers)
    run = start(f)
    assert start(f) == run
    result = poll(f, run)
    assert result["ci_run_id"] == "pipeline:release-42.7" and result["github_run_id"] is None
    assert request(f, headers={**headers, "X-CI-Run-ID":"new"}).status_code == 409
    other_headers = dict(headers, Authorization="Bearer "+other)
    assert request(f, "GET", PATH+"/"+run, headers=other_headers).status_code == 404
    assert request(f, headers=other_headers).status_code == 503
    assert request(f, headers={**headers, "X-GitHub-Run-ID":"25"}).status_code == 422
    assert request(f, headers={**headers, "X-CI-Run-ID":"bad id"}).status_code == 422
    monkeypatch.setenv("AIQA_CI_SCOPES_JSON", json.dumps([second]))
    assert request(f, "GET", PATH+"/"+run).status_code == 401


def test_ci_registry_rejects_ambiguous_or_partial_configuration(ci, monkeypatch):
    profile = ci_profile(ci, ci["headers"]["Authorization"].split()[1])
    for raw in ("", "{}", "invalid", json.dumps([profile, profile]),
                json.dumps([profile, dict(profile, project_id=str(uuid4()))]),
                json.dumps([dict(profile, signer_sha256="")]),
                json.dumps([dict(profile, feature_stage="DEV")])):
        monkeypatch.setenv("AIQA_CI_SCOPES_JSON", raw)
        assert request(ci).status_code == 503
    with ci["store"].read_transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM ci_runs").fetchone()[0] == 0


def test_ci_openapi_describes_results_and_separate_advisory(ci):
    spec = ci["app"].openapi()
    for suffix, keys in (("", {"deployable","ci_run_id","cases","result_url"}),
                         ("/feature-tests", {"coverage","advisory","verdict","ci_run_id"})):
        for operation, code in (("post","202"),("get","200")):
            path = PATH + ("/{run_id}" if suffix or operation == "get" else "") + suffix
            response = spec["paths"][path][operation]["responses"][code]
            ref = response["content"]["application/json"]["schema"]["$ref"]
            model = spec["components"]["schemas"][ref.split("/")[-1]]
            if operation == "get":
                assert keys.issubset(model["required"])
                assert ("deployable" in model["properties"]) == (not suffix)
            else:
                assert ("feature_id" if suffix else "run_id") in model["required"]


def request(f, method="POST", path=PATH, *, headers=None, content=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, headers=f["headers"] if headers is None else headers,
                content=f["apk"] if content is None and method=="POST" and path==PATH else content)
    return asyncio.run(run())


@pytest.fixture
def ci(monkeypatch, request):
    import test_rx87_check_bindings as binding
    from copy import deepcopy
    definition = deepcopy(binding.DEF)
    definition["final_expected"] = [dict(id="final",kind="text",expected="done")]
    payload = deepcopy(binding.PAYLOAD)
    payload["check_targets"].append(dict(check_id="final",resource_id="com.example.app:id/title"))
    monkeypatch.setattr(binding,"DEF",definition)
    monkeypatch.setattr(binding,"PAYLOAD",payload)
    f = request.getfixturevalue("recorded")
    project, store, worker = str(f["project"]), f["store"], "ci-worker"
    suite, suite_version, resource, env, approval = [str(uuid4()) for _ in range(5)]
    with bound_auth_store(store):
        worker_token = enroll_worker(f["actor"], worker, "regression")
    with store.transaction() as c:
        saved = save(c, f)
        version = saved["case_version_id"]
        digest = c.execute("SELECT content_hash FROM case_versions WHERE version_id=?", (version,)).fetchone()[0]
        _approval(c, project, f["case"], version, approval, digest, "approved", None)
        c.execute("UPDATE automation_cases SET current_approval_id=? WHERE case_id=?", (approval, f["case"]))
        c.execute("INSERT INTO physical_resource_keys VALUES(?,?,?)", (resource,worker,SERIAL))
        seed_resource_alias(c,project,resource,target_kind="android")
        seed_inventory(c,resource)
        seed_presence(c,project,worker)
        c.execute("INSERT INTO environments(project_id,environment_id,name,next_revision,latest_revision_id) VALUES(?,'env','CI',2,?)", (project,env))
        c.execute("""INSERT INTO environment_revisions(project_id,environment_id,revision_id,revision,body_json,
            content_hash,actor_id,created_at) VALUES(?,'env',?,1,?,'env-hash','actor','2026-11-17T00:00:00+00:00')""",
            (project,env,json.dumps(dict(target_kind="android",package="com.example.app"))))
        c.execute("INSERT INTO suites(project_id,suite_id,name,target_kind) VALUES(?,?,'approved','android')",(project,suite))
        c.execute("INSERT INTO suite_versions VALUES(?,?,?,'frozen')",(project,suite,suite_version))
        c.execute("""INSERT INTO suite_entries(project_id,suite_version_id,entry_id,position,case_id,case_version_id,
            approval_id,data_name,environment_revision_id,resource_id,target_kind)
            VALUES(?,?,'entry',1,?,?,?,'default',?,?,'android')""",(project,suite_version,f["case"],version,approval,env,resource))
    token = uuid4().hex
    for k,v in dict(TOKEN_SHA256=hashlib.sha256(token.encode()).hexdigest(), PROJECT_ID=project,
                    SUITE_VERSION_ID=suite_version, RESOURCE_ID=resource, SIGNER_SHA256="a"*64).items():
        monkeypatch.setenv("AIQA_CI_"+k,v)
    inspect = app_builds.inspect_apk
    monkeypatch.setattr(app_builds, "inspect_apk",
        lambda spec, tool: replace(inspect(spec, "fixture-meta"),version_code="42",signer_sha256="a"*64))
    apk = _apk_bytes()
    headers = {"Authorization":"Bearer "+token,"Idempotency-Key":"pr-25","X-Commit-SHA":"b"*40,
               "X-APK-SHA256":hashlib.sha256(apk).hexdigest(),"X-GitHub-Run-ID":"25",
               "Content-Type":"application/vnd.android.package-archive"}
    return {**f,"pid":project,"resource":resource,"version":version,"worker":worker,"worker_token":worker_token,
            "headers":headers,"apk":apk,"suite_version":suite_version}


def start(f):
    result = request(f)
    assert result.status_code==202, result.text
    return result.json()["run_id"]


def poll(f, run):
    from aiqa.api.ci_contracts import SmokeReport
    response = request(f,"GET",PATH+"/"+run)
    assert response.status_code==200, response.text
    SmokeReport.model_validate(response.json(), strict=True)
    return response.json()


def claim(f, *, capable=True):
    headers = {"Authorization":"Bearer "+f["worker_token"],"Idempotency-Key":uuid4().hex}
    payload = {"boot_id":"fixture-boot","now":datetime.now(timezone.utc).isoformat(),"project_id":f["pid"]}
    if capable:
        payload["ci_android"] = "apk-reset-v1"
    return request(f, path="/api/v1/worker/claims", headers=headers, content=json.dumps(payload))


def test_scope_hash_duplicate_and_claim(ci, monkeypatch):
    headers = ci["headers"]
    for token in ("", "Bearer "+ci["worker_token"], "Bearer "+uuid4().hex):
        assert request(ci,headers={**headers,"Authorization":token}).status_code == 401
    assert request(ci,headers={**headers,"X-APK-SHA256":"0"*64}).status_code == 422
    with ci["store"].transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM app_builds").fetchone()[0] == 0
    run = start(ci)
    assert start(ci) == run
    assert request(ci,headers={**headers,"X-Commit-SHA":"a"*40}).status_code == 409
    other = ci["apk"] + b"other"
    assert request(ci,headers={**headers,"X-APK-SHA256":hashlib.sha256(other).hexdigest()},content=other).status_code == 409
    assert request(ci,headers={**headers,"Idempotency-Key":"other"}).status_code == 409
    assert request(ci,"GET",PATH+"/"+run,headers={}).status_code == 401
    result = poll(ci,run)
    assert result["ci_run_id"] == result["github_run_id"] == "25"
    assert result["status"] == "queued" and not result["deployable"]
    assert result["apk_sha256"] == headers["X-APK-SHA256"] and len(result["cases"]) == 1
    assert claim(ci,capable=False).status_code == 204
    response = claim(ci)
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["physical_key_id"] == ci["resource"]
    assert job["snapshot"]["limits"]["build_hash"] == "sha256:"+headers["X-APK-SHA256"]
    assert poll(ci,run)["status"] == "running"
    monkeypatch.setenv("AIQA_CI_RESOURCE_ID",str(uuid4()))
    assert request(ci,"GET",PATH+"/"+run).status_code == 404


def test_offline_and_timeout(ci):
    with ci["store"].transaction() as c:
        c.execute("UPDATE resource_inventory SET state='offline'")
    assert request(ci).status_code == 503
    with ci["store"].transaction() as c:
        c.execute("UPDATE resource_inventory SET state='ready'")
    run = start(ci)
    with ci["store"].transaction() as c:
        c.execute("UPDATE ci_runs SET deadline=?", ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),))
    result = poll(ci,run)
    assert result["status"] == "timed_out" and not result["deployable"]
    assert claim(ci).status_code == 204
    assert start(ci)==run


def prepared_job(ci, tmp_path, *, wrong_installed_hash=False, claimed=None):
    from aiqa.environments.android_app_launch import AppLaunchReceipt
    from aiqa.worker.android_jobs import http_apk_provider, http_app_build_fetcher
    from aiqa.worker.android_prepare import AndroidTargetPreparer
    from aiqa.worker.case_context import resolve_claim_case_context
    from aiqa.worker.dispatch_journal import DispatchJournal
    from aiqa.worker.http_client import WorkerHttpClient, WorkerClientSettings, SyncASGITransport
    from test_rx_34 import _observation
    from test_rx_75 import FakeAdb, _done
    if claimed is None:
        run = start(ci)
        with WorkerHttpClient(WorkerClientSettings("https://127.0.0.1", ci["worker_token"]),
                              transport=SyncASGITransport(ci["app"])) as client:
            client.ci_android = True
            job = client.claim(boot_id="fixture-boot", now=datetime.now(timezone.utc).isoformat(),
                               idempotency_key=uuid4().hex, project_id=ci["pid"])
    else:
        run,job = claimed
    pin = resolve_claim_case_context(job, required=True)
    fake = FakeAdb()
    def adb(argv, **kw):
        if argv[3:6] == ["shell","dumpsys","package"]:
            return _done(0,b"versionCode=42 minSdk=24")
        if wrong_installed_hash and argv[3:5] == ["shell","sha256sum"]:
            fake.sha = "0"*64
        return fake(argv,**kw)
    def launch(package, *, before_native_send):
        before_native_send()
        assert [x[3] for x in fake.mutating()] == ["install","shell"]
        assert fake.mutating()[-1][3:] == ["shell","pm","clear",package]
        return AppLaunchReceipt(package, package+"/.Main")
    with WorkerHttpClient(WorkerClientSettings("https://127.0.0.1",ci["worker_token"]),
                          transport=SyncASGITransport(ci["app"])) as client:
        client.acknowledge(project_id=ci["pid"],job_id=job["job_id"],generation=1,runner_nonce=str(uuid4()),
                           now=datetime.now(timezone.utc).isoformat(), idempotency_key="ack-"+job["attempt_id"])
        p = AndroidTargetPreparer(capture=lambda:_observation(),launch=launch,client=client,
            journal=DispatchJournal(tmp_path/"ci.jsonl"),
            build_driver=app_builds.AdbInstallDriver(tmp_path / "adb", SERIAL, run=adb),
            ci_sources=(http_app_build_fetcher(client), http_apk_provider(client,tmp_path/"apk")))
        if wrong_installed_hash:
            from aiqa.worker.android_prepare import AppPreparationFailed
            with pytest.raises(AppPreparationFailed, match="build_mismatch"):
                p.prepare(job,pin,checkpoint=lambda:None)
            assert [x[3] for x in fake.mutating()] == ["install"]
        else:
            p.prepare(job,pin,checkpoint=lambda:None)
    return run,job


def complete(ci,run,job,mode):
    from aiqa.contracts.worker_attempt import WorkerAttemptFinishInput
    from aiqa.store.artifacts import publish_durable
    from aiqa.store.evidence import _cursor
    from aiqa.store.models import WorkerScope
    from aiqa.store.queue import finish_worker_attempt
    from test_replay_check_results import coverage
    from test_rx_34 import _observation
    pid, attempt = ci["pid"], job["attempt_id"]
    stamp = datetime.now(timezone.utc)
    context = job["snapshot"]["case_context"]
    with ci["store"].transaction() as c:
        item = c.execute("SELECT case_run_id FROM jobs WHERE job_id=?",(job["job_id"],)).fetchone()[0]
        checks = []
        for line in (2,5):
            action = "runtime-"+str(line)
            c.execute("""INSERT INTO actions(project_id,attempt_id,action_seq,step_id,action_id,proposal_hash,
                dispatch_state,case_id,case_version_id,outcome_known) VALUES(?,?,?,?,?,'proposal','observed',?,?,1)""",
                (pid,attempt,line,action,action,ci["case"],ci["version"]))
            for role in ("after","log"):
                art = uuid4()
                data = _observation().png if role=="after" else b"checked"
                if mode == "corrupt" and role == "after":
                    data = data[:16]
                obj = publish_durable(ci["store"].config.artifacts_dir,UUID(pid),art,
                                      ".png" if role=="after" else ".log",data)
                c.execute("INSERT INTO artifact_refs(project_id,artifact_id,attempt_id,action_id) VALUES(?,?,?,?)",
                          (pid,str(art),attempt,action))
                c.execute("""INSERT INTO artifact_objects(project_id,artifact_id,object_key,content_hash,byte_length,
                    media_type,owner_id,status,acked,custody,stored_at,owner_kind,attempt_id,action_id,role,job_id,generation)
                    VALUES(?,?,?,?,?,?,?,'ready',1,'stored',?,'ITEM',?,?,?,?,1)""",
                    (pid,str(art),obj.object_key,obj.content_hash,len(data),"image/png" if role=="after" else "text/plain",
                     item,stamp.isoformat(),attempt,action,role,job["job_id"]))
            if line==2 and not context["steps"][0]["expected"]:
                continue
            if line==5 and mode=="missing":
                continue
            value = coverage({"context":context}, "c1" if line==2 else "final",action=action,
                             status="violated" if mode=="fail" and line==2 else "satisfied")
            checks.append(value)
        for seqno in range(1,11):
            detail = json.dumps(dict(phase="after",action_id="runtime-"+str(seqno//2),action_seq=seqno//2,sanitized=True))
            c.execute("""INSERT INTO attempt_events(project_id,event_id,attempt_id,local_seq,captured_at,event_type,
                minimum_facts,payload_hash,body_hash,detail_payload) VALUES(?,?,?,?,?,?,'{}','hash','body',?)""",
                (pid,str(uuid4()),attempt,seqno,stamp.isoformat(),"action.observed" if seqno in (4,10) else "fixture.prefix",detail))
        seq, ack = _cursor(c, UUID(pid), attempt)
        finish = WorkerAttemptFinishInput(UUID(pid),UUID(job["job_id"]),UUID(attempt),1,"completed",seq,seq,
            ack,job["snapshot"]["digest"],True,False,check_results=tuple(checks))
        return finish_worker_attempt(c,WorkerScope(ci["worker"],(UUID(pid),),(job["snapshot"]["purpose"],)),finish,
                                     request_key="finish-"+attempt,body_hash="finish",now=stamp)


@pytest.mark.parametrize("mode", ["pass","fail","missing","corrupt","revoked"])
def test_release_requires_all_assertions_and_real_screenshots(ci,tmp_path,mode):
    run, job = prepared_job(ci,tmp_path)
    complete(ci,run,job,mode)
    if mode == "revoked":
        with ci["store"].transaction() as c:
            prior, digest = c.execute("SELECT approval_id,version_hash FROM approval_events WHERE case_version_id=?",
                                      (ci["version"],)).fetchone()
            _approval(c,ci["pid"],ci["case"],ci["version"],str(uuid4()),digest,"revoked",prior)
    report = poll(ci,run)
    case = report["cases"][0]
    assert case["installation_verified"], report
    assert report["deployable"] == (mode=="pass"), report
    assert len(case["assertions"]) == 2
    if mode == "corrupt":
        assert case["assertions"][0]["reason"] == "missing_screenshot"
    if mode == "revoked":
        assert not case["approval_valid"] and case["result"] == "PASS"
    if mode=="fail":
        assert case["assertions"][0]["verdict"]=="FAIL"
    if mode=="missing":
        assert not case["assertions"][1]["evaluated"]
    if mode=="pass":
        assert report["status"]=="passed" and case["assertions"][0]["screenshots"]
        with ci["store"].transaction() as c:
            c.execute("UPDATE artifact_objects SET custody='expired' WHERE attempt_id=? AND role='after'",
                      (job["attempt_id"],))
        assert not poll(ci,run)["deployable"]


def test_ci_rejects_different_signer_and_revoked_approval(ci,monkeypatch):
    monkeypatch.setenv("AIQA_CI_SIGNER_SHA256","c"*64)
    assert request(ci).status_code == 422
    monkeypatch.setenv("AIQA_CI_SIGNER_SHA256","a"*64)
    with ci["store"].transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM app_builds").fetchone()[0] == 0
        prior, digest = c.execute("SELECT approval_id,version_hash FROM approval_events WHERE case_version_id=?",
                                  (ci["version"],)).fetchone()
        _approval(c,ci["pid"],ci["case"],ci["version"],str(uuid4()),digest,"revoked",prior)
    assert request(ci).status_code == 422
    with ci["store"].transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM ci_runs").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM app_builds").fetchone()[0] == 0


def test_active_timeout_revokes_download_and_blocks_promotion(ci):
    run = start(ci)
    job = claim(ci).json()
    path = f'/api/v1/projects/{ci["pid"]}/app-builds/{job["snapshot"]["limits"]["build_id"]}/content'
    headers = {"Authorization":"Bearer "+ci["worker_token"]}
    assert request(ci,"GET",path,headers=headers).status_code==200
    with ci["store"].transaction() as c:
        c.execute("UPDATE ci_runs SET deadline=?", ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),))
    assert poll(ci,run)["status"] == "timed_out"
    assert request(ci,"GET",path,headers=headers).status_code==404
    with ci["store"].transaction() as c:
        assert c.execute("SELECT status FROM jobs WHERE job_id=?",(job["job_id"],)).fetchone()[0]=="cancel_requested"


def test_concurrent_retry_creates_only_one_execution(ci):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(start, [ci,ci]))
    assert len(set(ids))==1
    with ci["store"].transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM jobs WHERE purpose='regression'").fetchone()[0]==1


def test_ci_reservation_blocks_other_jobs_on_that_device(ci):
    from aiqa.store.queue import claim_queued_job
    from aiqa.store.models import WorkerScope
    start(ci)
    with ci["store"].transaction() as c:
        limits = json.dumps(dict(resource_id=ci["resource"],kind="installed_apps",provider="worker"))
        c.execute("""INSERT INTO jobs(project_id,job_id,purpose,payload_hash,source_refs,limits,status)
                     VALUES(?,?,'resource_probe','hash',?,?,'queued')""",
                     (ci["pid"],str(uuid4()),json.dumps([ci["resource"]]),limits))
        assert claim_queued_job(c,WorkerScope(ci["worker"],(ci["project"],),("resource_probe",)),
                                datetime.now(timezone.utc)) is None
    assert claim(ci).status_code==200


def test_installed_hash_mismatch_stops_before_clear_and_launch(ci, tmp_path):
    run, _ = prepared_job(ci, tmp_path, wrong_installed_hash=True)
    report = poll(ci, run)
    assert not report["deployable"] and not report["cases"][0]["installation_verified"]


def test_two_entries_share_reservation_and_need_both_results(ci, tmp_path):
    with ci["store"].transaction() as c:
        c.execute("""INSERT INTO suite_entries(project_id,suite_version_id,entry_id,position,case_id,
            case_version_id,approval_id,data_name,environment_revision_id,resource_id,target_kind)
            SELECT project_id,suite_version_id,'second',2,case_id,case_version_id,approval_id,'other',
            environment_revision_id,resource_id,target_kind FROM suite_entries WHERE suite_version_id=?""",
            (ci["suite_version"],))
    run, first = prepared_job(ci, tmp_path)
    complete(ci, run, first, "pass")
    partial = poll(ci, run)
    assert partial["cases"][0]["passed"] and not partial["deployable"]
    assert request(ci, headers={**ci["headers"],"Idempotency-Key":"another"}).status_code == 409
    from aiqa.worker.http_client import WorkerHttpClient, WorkerClientSettings, SyncASGITransport
    assert claim(ci).status_code == 204  # Previous lease still awaiting worker cleanup.
    with WorkerHttpClient(WorkerClientSettings("https://127.0.0.1", ci["worker_token"]),
                          transport=SyncASGITransport(ci["app"])) as client:
        client.confirm_cleanup(project_id=ci["pid"], job_id=first["job_id"], attempt_id=first["attempt_id"],
                               generation=1, physical_key_id=ci["resource"], proof_refs=["cleanup"],
                               now=datetime.now(timezone.utc).isoformat(), idempotency_key=uuid4().hex)
    same_run, second = prepared_job(ci, tmp_path)
    assert same_run == run and first["job_id"] != second["job_id"]
    assert first["physical_key_id"] == second["physical_key_id"] == ci["resource"]
    complete(ci, run, second, "fail")
    report = poll(ci, run)
    assert report["status"] == "failed" and not report["deployable"]
    assert [case["passed"] for case in report["cases"]] == [True, False]


def test_ci_postgres_admission_and_decision(pg_store, request, monkeypatch, tmp_path):
    from aiqa.store.database import StorageConfig
    monkeypatch.setattr(StorageConfig, "from_settings", lambda _: pg_store.config)
    ci = request.getfixturevalue("ci")
    run, job = prepared_job(ci, tmp_path)
    assert start(ci) == run
    complete(ci, run, job, "pass")
    assert poll(ci, run)["deployable"]


def test_hosted_ci_still_requires_https_and_cannot_access_project_pages(ci, tmp_path):
    from test_supabase_auth import settings_for
    app = ci["app"]
    app.state.settings = settings_for(tmp_path)
    assert request(ci).status_code == 403
    ci["headers"]["X-Forwarded-Proto"] = "https"
    run = start(ci)
    url = poll(ci, run)["result_url"]
    assert url == app.state.settings.public_origin + f'/ui/projects/{ci["pid"]}/executions/{run}'
    assert request(ci, "GET", url).status_code == 303
    assert request(ci, "GET", PATH + "/" + run, headers={"X-Forwarded-Proto":"https"}).status_code == 401
