"""One idempotent advisory per immutable smoke run. No approval or release writes."""
import json
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from aiqa.domain.ci_runs import CiRejected
from aiqa.domain.ci_results import execution_cases
from aiqa.domain.hashing import canonical_hash
from aiqa.domain.pr_plan import create_candidate, generate
from aiqa.models.safety import _can_send
from aiqa.store.models import Actor


def configuration():
    try:
        env = os.environ
        stage = env["AIQA_CI_FEATURE_STAGE"]
        if stage not in ("DEV","STG"):
            raise ValueError()
        return (str(UUID(env["AIQA_CI_FEATURE_ACTOR_ID"])),
                str(UUID(env["AIQA_CI_FEATURE_ENVIRONMENT_REVISION_ID"])), stage)
    except (ValueError,KeyError):
        raise CiRejected("feature_tests_disabled",503) from None


def submit(store, app, scope, run, key, doc):
    project = str(scope.project)
    fingerprint = canonical_hash(dict(run=run,document=doc),"canon-json-v1")
    now = datetime.now(timezone.utc)
    feature = str(uuid4())
    with store.transaction() as c:
        target = c.execute("""SELECT s.build_id,b.package_name,i.signer_sha256 FROM ci_runs s
            JOIN app_builds b ON b.project_id=s.project_id AND b.build_id=s.build_id AND b.content_hash=s.apk_hash
            JOIN app_build_identities i ON i.project_id=s.project_id AND i.build_id=s.build_id
            WHERE s.project_id=? AND s.scope_hash=? AND s.run_id=?""",(project,scope.key,run)).fetchone()
        if not target:
            raise CiRejected("not_found",404)
        prior = c.execute("""SELECT feature_id,request_key,request_hash FROM pr_features
            WHERE project_id=? AND (run_id=? OR request_key=?)""",(project,run,key)).fetchall()
        if prior:
            if len(prior)!=1 or tuple(prior[0][1:])!=(key,fingerprint):
                raise CiRejected("idempotency_conflict",409)
            return prior[0][0]
        owner, environment, stage = configuration()
        build, package, signer = target
        env = c.execute("SELECT body_json FROM environment_revisions WHERE project_id=? AND revision_id=?",
                        (project,environment)).fetchone()
        profile = json.loads(env[0]) if env else {}
        if (not scope.signer or signer != scope.signer or profile.get("target_kind") != "android"
                or profile.get("package",profile.get("android_package")) != package
                or not _can_send(c,project,owner,store.config.hosted)):
            raise CiRejected("unsafe_feature_configuration",403)
        c.execute("""INSERT INTO pr_features(feature_id,run_id,project_id,request_key,request_hash,document_json,
            actor_id,environment_id,stage,created_at,deadline,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,'planning')""",
            (feature,run,project,key,fingerprint,json.dumps(doc,ensure_ascii=False),owner,environment,stage,
             now.isoformat(),(now+timedelta(seconds=scope.timeout)).isoformat()))
    actor = Actor(UUID(owner),scope.project,False)
    reason = "planning_failed"
    try:
        plans = generate(store,app,actor,feature,doc,package)
        reason = "candidate_creation_failed"
        with store.transaction() as c:
            if not c.execute("SELECT 1 FROM pr_features WHERE feature_id=? AND state='planning' AND deadline>?",
                             (feature,datetime.now(timezone.utc).isoformat())).fetchone():
                return feature
            for position, plan in enumerate(plans):
                case, version = create_candidate(store,c,actor,doc,plan,environment,build,package,str(scope.resource))
                c.execute("""INSERT INTO pr_candidates(candidate_id,feature_id,position,plan_json,case_id,
                    input_version_id,state) VALUES(?,?,?,?,?,?,'queued')""",
                    (str(uuid4()),feature,position,json.dumps(plan,ensure_ascii=False),case,version))
            c.execute("UPDATE pr_features SET state=?,reason=? WHERE feature_id=?",
                      ("running" if plans else "finished","" if plans else "no_testable_requirements",feature))
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("PR test %s %s (%s)",feature,reason,type(exc).__name__)
        # A provider error may contain credentials or raw prompts. Never retry an uncertain dispatch.
        with store.transaction() as c:
            c.execute("UPDATE pr_features SET state='error',reason=? WHERE feature_id=? AND state='planning'",
                      (reason,feature))
    return feature


def approved(c, project, case, version):
    return bool(version and c.execute("""SELECT 1 FROM approval_events a JOIN case_versions v
        ON v.project_id=a.project_id AND v.case_id=a.case_id AND v.version_id=a.case_version_id
        AND v.content_hash=a.version_hash WHERE a.project_id=? AND a.case_id=? AND a.case_version_id=?
        AND a.event_kind='approved' AND NOT EXISTS (SELECT 1 FROM approval_events r
            WHERE r.project_id=a.project_id AND r.prior_approval_id=a.approval_id AND r.event_kind='revoked')""",
        (project,case,version)).fetchone())


def report(c,root,scope,run,origin):
    return project_report(c,root,str(scope.project),scope.key,str(scope.resource),run,origin)


def project_report(c,root,project,scope_key,resource,run,origin):
    row = c.execute("""SELECT f.feature_id,f.document_json,f.state,f.reason,f.deadline,s.apk_hash,s.build_id,
        s.worker_id,s.commit_sha,s.github_run_id FROM pr_features f JOIN ci_runs s ON s.run_id=f.run_id
        WHERE f.project_id=? AND s.scope_hash=? AND s.run_id=?""",(project,scope_key,run)).fetchone()
    if not row:
        raise CiRejected("not_found",404)
    feature,raw,state,reason,deadline,digest,build,worker,commit,github=row
    doc = json.loads(raw)
    base = f"{origin}/ui/projects/{project}"
    cases = []
    rows = c.execute("""SELECT candidate_id,plan_json,case_id,version_id,recording_id,trial_id,state,reason
        FROM pr_candidates WHERE feature_id=? ORDER BY position""",(feature,)).fetchall()
    for candidate,plan,case,version,recording,trial,status,why in rows:
        entry = dict(**json.loads(plan),case_id=case,case_version_id=version,recording_id=recording,
            status=status,reason=why,verdict="INCONCLUSIVE",approved=approved(c,project,case,version),
            review_url=base+"/cases/"+case+"/review"+("?version="+version if version else ""),assertions=[])
        if trial:
            entry["result_url"] = base+"/executions/"+trial
            checks = execution_cases(c,root,project,trial,run,resource,digest,build,worker,base,
                                     set(),candidate=candidate)
            if len(checks)==1 and (checks[0]["case_id"],checks[0]["case_version_id"])==(case,version):
                result = checks[0]
                entry["assertions"]=result["assertions"]
                if status=="finished" and result["installation_verified"]:
                    if result["passed"]:
                        entry["verdict"]="PASS"
                    elif any(a["verdict"]=="FAIL" for a in result["assertions"]):
                        entry["verdict"]="FAIL"
        cases.append(entry)
    lines=[]
    for i,text in enumerate(doc["requirements"],1):
        values=[x["verdict"] for x in cases if x["line"]==i]
        lines.append(dict(line=i,text=text,planned=bool(values),
                          evaluated=bool(values) and "INCONCLUSIVE" not in values))
    if any(item["verdict"] == "FAIL" for item in cases):
        verdict = "FAIL"
    elif state=="finished" and lines and all(line["evaluated"] for line in lines):
        verdict = "PASS"
    else:
        verdict = "INCONCLUSIVE"
    return dict(feature_id=feature,run_id=run,pr_number=doc["pr_number"],title=doc["title"],status=state,verdict=verdict,
        advisory=True,reason=reason,deadline=deadline,commit_sha=commit,github_run_id=github,
        apk_sha256=digest.removeprefix("sha256:"),requirements=lines,cases=cases,
        coverage=dict(total=len(lines),planned=sum(x["planned"] for x in lines),evaluated=sum(x["evaluated"] for x in lines)),
        result_url=base+"/ai-tests?feature="+feature)
