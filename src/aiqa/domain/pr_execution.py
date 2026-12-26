"""Durable PR state transitions driven by an idle CI worker, never by a browser."""
from datetime import datetime, timezone
import json
import logging
from uuid import UUID

from aiqa.contracts.jobs import IdempotencyKey
from aiqa.domain.ci_runs import configured_scope, refresh_runs
from aiqa.domain.executions import enqueue_execution, execution_item_pins, preview_execution
from aiqa.domain.pr_features import configuration
from aiqa.models.safety import _can_send
from aiqa.recording.check_bindings import load_check_binding_context, save_check_bindings
from aiqa.recording.mobile_agent_admission import require_recording_report, runtime_for_app
from aiqa.recording.service import RecordingStartInput, start_recording
from aiqa.store.models import Actor, Transaction


def expire(c, now):
    from aiqa.store.queue import cancel_job
    expired = c.execute("""SELECT feature_id,project_id,actor_id FROM pr_features
        WHERE state IN ('planning','running') AND deadline<=?""",(now.isoformat(),)).fetchall()
    for feature, project, owner in expired:
        actor = Actor(UUID(owner),UUID(project),False)
        jobs = c.execute("""SELECT j.job_id,j.status FROM pr_candidates p JOIN jobs j
            ON j.job_id IN (p.recording_job,p.trial_job) AND j.project_id=?
            WHERE p.feature_id=? AND j.status IN ('queued','preparing','running')""",(project,feature)).fetchall()
        for job, status in jobs:
            key = IdempotencyKey(actor.actor_id,actor.project_scope,"cancel_job","pr-timeout-"+job)
            cancel_job(Transaction(c),actor,UUID(job),status,key)
        c.execute("""UPDATE pr_candidates SET state='timed_out',reason='deadline' WHERE feature_id=?
            AND state IN ('queued','recording','trial')""",(feature,))
        c.execute("UPDATE pr_features SET state='timed_out',reason='deadline' WHERE feature_id=?",(feature,))


def _trial(c, actor, row, pin):
    project = actor.project_scope
    recording = UUID(row["recording_id"])
    ctx = load_check_binding_context(c, project, recording)
    if ctx["input_case_version_id"] != row["input_version_id"]:
        raise ValueError("recording changed")
    plan = json.loads(row["plan_json"])
    if ctx["final_checks"][0]["expected_preview"] != plan["expected"][:120]:
        raise ValueError("expectation changed")
    manifest = ctx["source_manifest"]
    targets = [dict(check_id="final",resource_id=plan["resource_id"])] if plan["resource_id"] else []
    saved = save_check_bindings(c,actor,project,recording,expected_manifest_id=manifest["id"],
        expected_manifest_hash=manifest["hash"],bindings=dict(step_boundaries=[],check_targets=targets),
        request_key="pr-bind-"+pin["candidate_id"])
    version = saved["case_version_id"]
    spec = dict(name="PR trial",purpose="trial",source="single",failure_policy="stop_on_non_pass",
                self_healing_enabled=False,exclusions=[],build_id=row["build_id"],
                selection=dict(items=[dict(entry_id="item-1",case_version_id=version,
                environment_revision_id=row["environment_id"],resource_id=row["resource_id"],install_policy="none")]))
    tx=Transaction(c)
    preview=preview_execution(tx,actor,project,spec)
    if not preview.ready or len(preview.resolved_items)!=1:
        raise ValueError("trial unavailable")
    spec.update(preview_hash=preview.preview_hash,items=execution_item_pins(preview))
    receipt=enqueue_execution(tx,actor,project,spec,IdempotencyKey(actor.actor_id,project,
                              "enqueue_execution","pr-trial-"+pin["candidate_id"]))
    job=str(receipt.job_ids[0])
    c.execute("""UPDATE pr_candidates SET state='trial',version_id=?,trial_id=?,trial_job=?
                 WHERE candidate_id=?""",(version,str(receipt.execution_id),job,pin["candidate_id"]))
    return job


def _enqueue(c, app, row, actor):
    project = actor.project_scope
    key = row["candidate_id"]
    pin = dict(candidate_id=key,run_id=row["run_id"],worker_id=row["worker_id"],serial=row["native_id"],
               reset="clear_package",deadline=row["deadline"])
    if row["state"] == "queued":
        require_recording_report(c,project,row["resource_id"],worker_id=row["worker_id"],mode="original")
        case, version = row["case_id"], row["input_version_id"]
        digest = c.execute("""SELECT content_hash FROM case_versions WHERE project_id=?
                               AND case_id=? AND version_id=?""",(str(project),case,version)).fetchone()[0]
        receipt = start_recording(c,actor,project,RecordingStartInput(UUID(case),UUID(version),digest,
                                  row["resource_id"]),"pr-record-"+key,model_runtime=runtime_for_app(app))
        job = str(receipt.job_id)
        c.execute("""UPDATE pr_candidates SET state='recording',recording_id=?,recording_job=?
                     WHERE candidate_id=?""",(str(receipt.recording_id),job,key))
    else:
        job = _trial(c,actor,row,pin)
    limits = json.loads(c.execute("SELECT limits FROM jobs WHERE project_id=? AND job_id=?",
                                  (str(project),job)).fetchone()[0])
    if (limits["build_hash"] != row["apk_hash"] or limits["build_id"] != row["build_id"]
            or limits.get("self_healing_enabled",False)):
        raise ValueError("candidate pins changed")
    limits.update(feature=pin,resource_id=row["resource_id"])
    c.execute("UPDATE jobs SET limits=? WHERE project_id=? AND job_id=?",
              (json.dumps(limits,sort_keys=True),str(project),job))


def _finish(c, feature):
    c.execute("""UPDATE pr_features SET state='finished' WHERE feature_id=? AND state='running'
        AND NOT EXISTS(SELECT 1 FROM pr_candidates WHERE feature_id=?
        AND state IN ('queued','recording','trial'))""",(feature,feature))


def advance(store, app, worker):
    from aiqa.store.queue import physical_scope_is_leased
    now = datetime.now(timezone.utc)
    with store.transaction() as c:
        refresh_runs(c,now)
        expire(c,now)
        cursor = c.execute("""SELECT p.*,f.project_id,f.actor_id,f.environment_id,f.stage,f.deadline,
            s.run_id,s.resource_id,s.worker_id,s.native_id,s.build_id,s.apk_hash,s.scope_hash
            FROM pr_features f JOIN ci_runs s ON s.run_id=f.run_id JOIN pr_candidates p ON p.feature_id=f.feature_id
            WHERE f.project_id=? AND s.worker_id=? AND f.state='running' AND s.state!='active'
            AND p.state IN ('queued','recording','trial')
            AND NOT EXISTS(SELECT 1 FROM ci_runs other WHERE other.native_id=s.native_id AND other.state='active')
            ORDER BY f.created_at,p.position LIMIT 1""",(str(worker.permitted_projects[0]),worker.worker_id))
        record=cursor.fetchone()
        if not record:
            return
        row=dict(zip((col[0] for col in cursor.description),record))
        if physical_scope_is_leased(c,row["resource_id"]):
            return
        key,feature = row["candidate_id"],row["feature_id"]
        if row["state"] != "queued":
            previous = row["recording_job"] if row["state"]=="recording" else row["trial_job"]
            status = c.execute("SELECT status FROM jobs WHERE project_id=? AND job_id=?",
                               (row["project_id"],previous)).fetchone()[0]
            if status in ("preparing","running","queued","cancel_requested","finalizing"):
                return
            if status != "completed" or row["state"]=="trial":
                state,reason = ("finished","") if status=="completed" else ("error",row["state"]+"_"+status)
                c.execute("UPDATE pr_candidates SET state=?,reason=? WHERE candidate_id=?",(state,reason,key))
                _finish(c,feature)
                return
        actor=Actor(UUID(row["actor_id"]),UUID(row["project_id"]),False)
        c.execute("SAVEPOINT advance_pr")
        try:
            if (configuration() != (row["actor_id"],row["environment_id"],row["stage"])
                    or configured_scope().key != row["scope_hash"]
                    or not _can_send(c,row["project_id"],row["actor_id"],store.config.hosted)):
                raise ValueError("feature permission changed")
            _enqueue(c,app,row,actor)
        except Exception as exc:
            logging.getLogger(__name__).warning("PR candidate %s %s (%s)",key,row["state"],type(exc).__name__)
            c.execute("ROLLBACK TO advance_pr")
            reason = "recording_unavailable" if row["state"]=="queued" else "trial_unavailable"
            c.execute("UPDATE pr_candidates SET state='error',reason=? WHERE candidate_id=?",(reason,key))
            _finish(c,feature)
        finally:
            c.execute("RELEASE advance_pr")


def active_job(c, project, worker, job, physical, now):
    return c.execute("""SELECT s.build_id,s.apk_hash FROM pr_candidates p
        JOIN pr_features f ON f.feature_id=p.feature_id JOIN ci_runs s ON s.run_id=f.run_id
        JOIN physical_resource_keys k ON k.physical_key_id=s.resource_id AND k.native_id=s.native_id
        WHERE f.project_id=? AND s.worker_id=? AND s.resource_id=? AND k.worker_id=s.worker_id
          AND f.state='running' AND f.deadline>? AND
          ((p.state='recording' AND p.recording_job=?) OR (p.state='trial' AND p.trial_job=?))""",
        (project,worker,physical,now.isoformat(),job,job)).fetchone()


def close_after_cleanup(c, confirmation, released, now):
    """Close the last trial even if the worker exits before the next poll."""
    row = c.execute("""SELECT p.feature_id,p.candidate_id,p.state,j.status FROM pr_candidates p
        JOIN pr_features f ON f.feature_id=p.feature_id JOIN jobs j ON j.project_id=f.project_id
        AND j.job_id IN (p.recording_job,p.trial_job)
        WHERE j.project_id=? AND j.job_id=? AND f.state='running'
        AND ((p.state='trial' AND p.trial_job=j.job_id) OR (p.state='recording' AND p.recording_job=j.job_id))""",
        (str(confirmation.project_id),str(confirmation.job_id))).fetchone()
    if not row:
        return
    expire(c,now)
    feature,candidate,phase,status=row
    if released and status=="completed" and phase=="recording":
        return  # Only the next idle claim may start a trial.
    success = released and status=="completed"
    why = "" if success else (phase+"_"+status if released else "cleanup_failed")
    c.execute("UPDATE pr_candidates SET state=?,reason=? WHERE candidate_id=? AND state=?",
              ("finished" if success else "error",why,candidate,phase))
    _finish(c,feature)
