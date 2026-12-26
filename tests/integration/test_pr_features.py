"""A PR advisory must never change the smoke verdict or manufacture approval."""
import asyncio
import json
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
import pytest

from aiqa.api.auth import bound_auth_store, enroll_worker
from aiqa.models.broker import ServerModelGateway
from aiqa.models.openai_server import OpenAIServerProvider
from aiqa.security.secrets import MemorySecretBackend, bind_secret_store, build_server_secret_resolver
from aiqa.store.models import Actor, SecretInput
from test_ci_runs import ci, claim, start, poll, request, recorded, ux_app
from tests.integration.test_hs2_postgres import pg_store
from ux_support import session

DOC = {"pr_number": 24, "title": "상품 검색", "requirements": "- 검색 결과에 mouse 표시 com.example.app:id/title\n- 재고 표시"}
CASE = dict(line=1, objective="상품 검색에서 mouse 검색", expected="mouse", resource_id="com.example.app:id/title")


@pytest.fixture
def feature(ci, monkeypatch):
    from authoring_metadata_support import seed_recording_capability
    store, app = ci["store"], ci["app"]
    pid = ci["pid"]
    with store.transaction() as db:
        actor = db.execute("SELECT actor_id FROM projects WHERE project_id=?", (pid,)).fetchone()[0]
        env = db.execute("SELECT revision_id FROM environment_revisions WHERE project_id=?", (pid,)).fetchone()[0]
    settings = replace(app.state.settings, model_price_mode="estimate")
    app.state.settings = settings
    resolver = build_server_secret_resolver(settings, backend=MemorySecretBackend())
    app.state.secret_resolver = resolver
    with bind_secret_store(store):
        secret = resolver.put(Actor(UUID(actor),ci["project"],True),SecretInput(value="synthetic-private-key",name="plan"))
    with bound_auth_store(store):
        token = enroll_worker(ci["actor"],ci["worker"],"ci_android")
    with store.transaction() as db:
        for role in ("authoring","verification"):
            binding,version=str(uuid4()),str(uuid4())
            db.execute("""INSERT INTO model_bindings(project_id,binding_id,name,next_revision,latest_revision_id)
                VALUES(?,?,?,2,?)""",(pid,binding,role,version))
            db.execute("""INSERT INTO binding_revisions(project_id,binding_id,revision_id,revision,role,provider,
                endpoint_kind,endpoint,model,key_ref_id,key_revision,prompt_hash,tariff_id,compatibility_status,
                content_hash,actor_id,created_at) VALUES(?,?,?,1,?,'openai','https','https://api.openai.com/v1/responses',
                'gpt-6-luna',?,?,'prompt','tariff','compatible','hash',?,?)""",
                (pid,binding,version,role,str(secret.ref_id),secret.revision,actor,datetime.now(timezone.utc).isoformat()))
        seed_recording_capability(db,pid,ci["resource"],mode="original")
    for key, val in dict(ACTOR_ID=actor, ENVIRONMENT_REVISION_ID=env, STAGE="STG").items():
        monkeypatch.setenv("AIQA_CI_FEATURE_"+key,val)
    data = dict(**ci, worker_ci=token, calls=[], answer={"cases":[CASE]})
    def respond(req):
        data["calls"].append(req.url.path)
        return httpx.Response(200,json=dict(status="completed",id="resp1",model="gpt-6-luna",
            usage=dict(input_tokens=100,output_tokens=50,total_tokens=150),output=[dict(type="message",
            role="assistant",content=[dict(type="output_text",text=json.dumps(data["answer"]))])]))
    app.state.model_gateway = ServerModelGateway(provider=OpenAIServerProvider(transport=httpx.MockTransport(respond)),resolver=resolver)
    run = start(ci)
    data.update(run=run,path=f"/api/v1/ci/runs/{run}/feature-tests")
    return data


def send(f, body=DOC, method="POST", **changes):
    headers = {**f["headers"],"Content-Type":"application/json","Idempotency-Key":"feature",**changes}
    return request(f, method, f["path"], headers=headers, content=json.dumps(body) if method=="POST" else None)


def report(f):
    from aiqa.api.ci_contracts import AdvisoryReport
    response = send(f, method="GET")
    assert response.status_code == 200, response.text
    AdvisoryReport.model_validate(response.json(), strict=True)
    return response.json()


def submit(f):
    reply = send(f)
    assert reply.status_code == 202, reply.text
    return reply.json()["feature_id"]


def test_auth_and_advisory_do_not_modify_smoke(feature,monkeypatch):
    f=feature
    before=poll(f,f["run"])
    assert send(f,Authorization="Bearer "+f["worker_ci"]).status_code == 401
    assert send(f,dict(DOC,approve=True)).status_code == 422
    assert send(f,dict(DOC,requirements="- 실제 결제 진행")).status_code == 422
    assert not f["calls"]
    assert submit(f) == submit(f)
    assert len(f["calls"]) == 1
    assert send(f,dict(DOC,title="다른 제목")).status_code == 409
    assert poll(f,f["run"]) == before
    result=report(f)
    assert result["advisory"] and "deployable" not in result
    assert result["coverage"] == {"total":2,"planned":1,"evaluated":0}, result
    assert result["cases"][0]["expected"] == "mouse"
    assert result["cases"][0]["approved"] is False
    assert result["cases"][0]["status"] == "queued"
    monkeypatch.setenv("AIQA_CI_RESOURCE_ID",str(uuid4()))
    assert send(f,method="GET").status_code == 404


@pytest.mark.parametrize("invalid",[dict(expected="invented"),dict(line=9),dict(objective="계정 삭제"),
                                    dict(resource_id="other.app:id/title"),dict(approve=True)])
def test_untrusted_plan_cannot_start_device_or_pass(feature,invalid):
    feature["answer"]={"cases":[{**CASE,**invalid}]}
    submit(feature)
    assert report(feature)["status"]=="error"
    assert report(feature)["cases"]==[]
    assert len(feature["calls"])==1
    submit(feature)
    assert len(feature["calls"])==1


def finish_smoke(f):
    with f["store"].transaction() as db:
        db.execute("UPDATE jobs SET status='error' WHERE purpose='regression' AND status='queued'")
    assert poll(f,f["run"])["status"]=="failed"


def test_scoped_worker_and_recording(feature):
    f=feature
    submit(f)
    finish_smoke(f)
    assert claim(f).status_code == 204
    response=claim(dict(f,worker_token=f["worker_ci"]))
    assert response.status_code==200,(response.text,report(f))
    job=response.json()
    assert job["snapshot"]["purpose"]=="recording"
    assert job["snapshot"]["limits"]["feature"]["run_id"]==f["run"]
    assert job["snapshot"]["limits"]["build_hash"]=="sha256:"+f["headers"]["X-APK-SHA256"]
    assert job["physical_key_id"]==f["resource"]
    assert report(f)["cases"][0]["status"]=="recording"
    assert not poll(f,f["run"])["deployable"]


def test_feature_permissions_follow_selected_profile_at_dispatch(feature, monkeypatch):
    import os
    from test_ci_runs import ci_profile
    f = feature
    profile = ci_profile(f, f["headers"]["Authorization"].split()[1])
    second_token = uuid4().hex
    other = dict(ci_profile(f, second_token), project_id=str(uuid4()))
    monkeypatch.setenv("AIQA_CI_SCOPES_JSON", json.dumps([other, profile]))
    assert send(f).status_code == 503
    assert not f["calls"]
    for key in ("ACTOR_ID","ENVIRONMENT_REVISION_ID","STAGE"):
        profile["feature_"+key.lower()] = os.environ["AIQA_CI_FEATURE_"+key]
        monkeypatch.delenv("AIQA_CI_FEATURE_"+key)
    monkeypatch.setenv("AIQA_CI_SCOPES_JSON", json.dumps([other, profile]))
    submit(f)
    assert report(f)["ci_run_id"] == "25"
    assert send(f, method="GET", Authorization="Bearer "+second_token).status_code == 404
    assert send(f, Authorization="Bearer "+second_token).status_code == 404
    assert send(f, method="GET", Authorization="Bearer "+uuid4().hex).status_code == 401
    finish_smoke(f)
    assert claim(dict(f,worker_token=f["worker_ci"])).status_code == 200
    assert not poll(f,f["run"])["deployable"]


def test_candidate_in_authenticated_review_list(feature):
    f=feature
    submit(f)
    async def browse():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]),base_url="http://127.0.0.1") as cl:
            url=f'/ui/projects/{f["pid"]}/ai-tests'
            assert (await cl.get(url)).status_code in (401,403,404)
            await session(cl,f["pid"])
            page=await cl.get(url)
            assert page.status_code==200
            assert "PR #24" in page.text and "mouse" in page.text and "회귀" in page.text
            catalog=await cl.get(f'/ui/projects/{f["pid"]}/cases')
            assert catalog.status_code==200 and "AI 생성 테스트" in catalog.text
            assert "PR #24" not in catalog.text
    asyncio.run(browse())


def _record_then_trial(feature,tmp_path):
    from test_ci_runs import prepared_job
    from aiqa.store.artifacts import publish_durable
    from test_rx87_native_trace import mapping
    from aiqa.recording.service import finish_recording
    from aiqa.recording.manifests import RecordingFinishInput
    from aiqa.worker.http_client import WorkerHttpClient, WorkerClientSettings, SyncASGITransport
    f = feature
    submit(f)
    finish_smoke(f)
    f = dict(f,worker_token=f["worker_ci"])
    job=claim(f).json()
    prepared_job(f,tmp_path,claimed=(f["run"],job))
    rec=UUID(report(f)["cases"][0]["recording_id"])
    with f["store"].transaction() as c:
        artifact=uuid4()
        data=mapping().encode()
        obj=publish_durable(f["store"].config.artifacts_dir,f["project"],artifact,".log",data)
        c.execute("INSERT INTO artifact_refs(project_id,artifact_id,recording_id) VALUES (?,?,?)",
                  (f["pid"],str(artifact),str(rec)))
        c.execute("""INSERT INTO artifact_objects(project_id,artifact_id,object_key,content_hash,byte_length,media_type,
            owner_id,status,acked,custody,stored_at,owner_kind,attempt_id,role,job_id,generation)
            VALUES(?,?,?,?,?,'text/plain',?,'ready',1,'stored',?,'REC',?,'source',?,1)""",
            (f["pid"],str(artifact),obj.object_key,obj.content_hash,len(data),str(rec),
             datetime.now(timezone.utc).isoformat(),job["attempt_id"],job["job_id"]))
        finish_recording(c,f["actor"],f["project"],RecordingFinishInput(rec,"completed",10,(str(artifact),),"seal",mapping()))
        c.execute("UPDATE jobs SET status='completed' WHERE job_id=?",(job["job_id"],))
    assert claim(f).status_code == 204
    def cleanup(job):
        with WorkerHttpClient(WorkerClientSettings("https://127.0.0.1",f["worker_token"]),
                              transport=SyncASGITransport(f["app"])) as client:
            client.confirm_cleanup(project_id=f["pid"], job_id=job["job_id"], attempt_id=job["attempt_id"],
                generation=1,physical_key_id=f["resource"],proof_refs=["cleanup"],
                now=datetime.now(timezone.utc).isoformat(), idempotency_key=uuid4().hex)
    cleanup(job)
    replay=claim(f)
    assert replay.status_code==200, (replay.text,report(f))
    job=replay.json()
    assert job["snapshot"]["purpose"]=="trial" and not job["snapshot"]["self_healing_enabled"]
    candidate=report(f)["cases"][0]
    assert not candidate["approved"]
    prepared_job(f,tmp_path,claimed=(f["run"],job))
    return f,job,cleanup,candidate


def test_visual_case_reaches_trial_without_inventing_xml_target(feature,tmp_path):
    feature["answer"]={"cases":[dict(CASE,resource_id="")]}
    f,job,_,candidate=_record_then_trial(feature,tmp_path)
    assert candidate["status"]=="trial"
    assert job["snapshot"]["case_context"]["verification"][0]["method"]=="ai_visual"
    assert report(f)["verdict"]=="INCONCLUSIVE"


def test_unattended_recording_then_trial_still_requires_review(feature,tmp_path):
    from test_ci_runs import complete
    f,job,cleanup,candidate=_record_then_trial(feature,tmp_path)
    complete(dict(f,case=candidate["case_id"],version=candidate["case_version_id"]),f["run"],job,"pass")
    cleanup(job)
    done=report(f)
    assert claim(f).status_code==204
    assert done["status"]=="finished" and done["verdict"]=="INCONCLUSIVE"
    assert "?version="+candidate["case_version_id"] in done["cases"][0]["review_url"]
    assert done["cases"][0]["verdict"]=="PASS",done["cases"][0]
    assert done["coverage"]=={"total":2,"planned":1,"evaluated":1}
    assert not done["cases"][0]["approved"]
    async def review():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]),base_url="http://127.0.0.1") as client:
            await session(client,f["pid"])
            page=await client.get(done["cases"][0]["review_url"])
            assert page.status_code==200 and candidate["case_version_id"] in page.text
            denied=await client.post(f'/api/v1/case-versions/{candidate["case_version_id"]}/approvals',
                headers=f["headers"],json={})
            assert denied.status_code != 200 and denied.status_code != 201
    asyncio.run(review())
    assert not poll(f,f["run"])["deployable"]
    with f["store"].transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM approval_events WHERE case_id=?",(candidate["case_id"],)).fetchone()[0]==0
        assert c.execute("SELECT COUNT(*) FROM suite_entries WHERE case_id=?",(candidate["case_id"],)).fetchone()[0]==0


def test_timeout_is_advisory_and_prevents_late_claim(feature):
    f=feature
    submit(f)
    finish_smoke(f)
    with f["store"].transaction() as db:
        db.execute("UPDATE pr_features SET deadline='2001-01-01T00:00:00+00:00'")
    assert report(f)["status"]=="timed_out"
    assert claim(dict(f,worker_token=f["worker_ci"])).status_code==204
    assert poll(f,f["run"])["status"]=="failed"


def test_new_smoke_waits_for_lease_but_can_be_submitted_during_ai(feature):
    f=feature
    submit(f)
    finish_smoke(f)
    worker=dict(f,worker_token=f["worker_ci"])
    assert claim(worker).status_code==200
    newer=dict(f,headers={**f["headers"],"X-Commit-SHA":"e"*40,"Idempotency-Key":"new-commit"})
    smoke=start(newer)
    assert poll(newer,smoke)["status"]=="queued"
    assert claim(worker).status_code==204


def test_ai_error_cannot_block_successful_smoke(feature,tmp_path):
    from test_ci_runs import complete,prepared_job
    f=feature
    run, job=prepared_job(f,tmp_path)
    complete(f,run,job,"pass")
    before=poll(f,run)
    assert before["deployable"]
    f["answer"]={"cases":[dict(CASE,expected="invented")]}
    submit(f)
    assert report(f)["status"]=="error"
    assert poll(f,run)==before


def test_disable_before_claim_stops_recording(feature,monkeypatch):
    f=feature
    submit(f)
    finish_smoke(f)
    monkeypatch.delenv("AIQA_CI_FEATURE_STAGE")
    assert claim(dict(f,worker_token=f["worker_ci"])).status_code==204
    assert report(f)["cases"][0]["status"]=="error"


def test_dedicated_token_can_report_original_engine(feature):
    from aiqa.api.auth import worker_scope_from_token
    from aiqa.worker.presence import report_presence
    from aiqa.recording.mobile_agent_admission import authenticated_authoring_permissions, require_recording_report
    from aiqa.contracts.mobile_agent_engine import mobile_agent_engine_ref
    with bound_auth_store(feature["store"]):
        scope=worker_scope_from_token(feature["worker_ci"])
    with feature["store"].transaction() as db:
        session=report_presence(db,scope,"boot-new",datetime.now(timezone.utc))
        permissions=dict(authoring_mode="original",authoring_engine=mobile_agent_engine_ref(),
                         authoring_engine_boot_id=session.boot_id,authoring_engine_session_id=session.session_id)
        body=authenticated_authoring_permissions(db,scope,json.dumps(permissions),target_kind="android")
        db.execute("UPDATE resource_inventory SET permissions=? WHERE physical_key_id=?",(body,feature["resource"]))
        assert require_recording_report(db,feature["pid"],feature["resource"])=="original"


def test_visual_and_text_plan_deduplicate_concurrent_request(feature):
    from concurrent.futures import ThreadPoolExecutor
    f=feature
    f["answer"]["cases"].append(dict(line=2,objective="검색 결과의 재고 표시 확인",expected="재고",resource_id=""))
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(set(pool.map(submit,[f,f]))) == 1
    assert len(f["calls"]) == 1
    result=report(f)
    assert result["coverage"]==dict(total=2,planned=2,evaluated=0)
    with f["store"].transaction() as db:
        methods=[]
        for item in result["cases"]:
            raw=db.execute("SELECT settings_json FROM case_versions WHERE case_id=?",(item["case_id"],)).fetchone()[0]
            methods.append(json.loads(raw)["verifier_bindings"][0]["method"])
        assert methods==["deterministic","ai_visual"]


def test_pr_postgres_worker_and_trial(pg_store,request,monkeypatch,tmp_path):
    from aiqa.store.database import StorageConfig
    monkeypatch.setattr(StorageConfig,"from_settings",lambda _:pg_store.config)
    test_unattended_recording_then_trial_still_requires_review(request.getfixturevalue("feature"),tmp_path)
