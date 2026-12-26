"""Read-only release decision from the approved definition and the last attempt."""
from datetime import datetime, timezone
from io import BytesIO
import json
from uuid import UUID

from aiqa.contracts.check_evidence import supports_visual_pass
from aiqa.domain.ci_access import run_identity
from aiqa.domain.ci_runs import active_approvals, required_checks
from aiqa.store.artifacts import ArtifactRejected, expired_at, open_durable


def _object(root, row, now):
    key, digest, size, stored = row
    try:
        if not stored or expired_at(stored, now):
            return None
        body = open_durable(root, key, digest)
        return body if len(body) == size else None
    except (OSError, ValueError, ArtifactRejected):
        return None


def _valid_png(body):
    from PIL import Image

    try:
        with Image.open(BytesIO(body), formats=["PNG"]) as image:
            image.verify()
        return True
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return False


def _visual_call(c, project, attempt, check, action, image, digest, status, basis):
    rows = c.execute("""SELECT m.call_id,r.response_json FROM model_call_facts m
        JOIN model_request_receipts r ON r.project_id=m.project_id AND r.attempt_id=m.attempt_id AND r.call_id=m.call_id
        WHERE m.project_id=? AND m.attempt_id=? AND m.check_id=? AND m.role='verification'
          AND r.state='completed' AND r.status_code=200 AND r.charged=1""", (project, attempt, check)).fetchall()
    for call, raw in rows:
        body = json.loads(raw)
        result = body.get("result", {})
        if (body.get("provider_dispatched") is True and body.get("call_id") == call
                and body.get("verified_dispatch") == dict(action_id=action, artifact_id=image, image_hash=digest)
                and result.get("call_id") == call and result.get("check_id") == check
                and result.get("status") == status and result.get("sanitized_observed") == basis):
            return call
    return None


def _assertion(c, project, attempt, check, policy, rows, frames):
    key = check["id"]
    result = dict(check_id=key, method=policy, verdict="INCONCLUSIVE", evaluated=False,
                  screenshots=[], model_call_id=None, reason="missing_assertion")
    matches = [row for row in rows if row[0] == key]
    if len(matches) != 1:
        return result
    _, action, status, method, expected, reason, basis, raw = matches[0]
    result["reason"] = "unverified_assertion"
    if method != policy or expected != check["expected"] or status not in ("satisfied", "violated"):
        return result
    refs = json.loads(raw)
    if type(refs) is not list:
        return result
    evidence = [f for f in frames.get(action, []) if f["artifact_id"] in refs]
    result["screenshots"] = evidence
    visual = policy == "ai_visual" or check["kind"] == "visual" or reason.startswith("ai_visual_")
    if len(evidence) != 1:
        result["reason"] = "missing_screenshot"
        return result
    if visual:
        image = evidence[0]
        call = _visual_call(c, project, attempt, key, action, image["artifact_id"], image["sha256"], status, basis)
        if (not call or reason != "ai_visual_" + status or
                status == "satisfied" and not supports_visual_pass(basis, expected, check["kind"],
                    image["sha256"], action, key)):
            result["reason"] = "unverified_model_result"
            return result
        result["model_call_id"] = call
    result.update(evaluated=True, verdict="PASS" if status == "satisfied" else "FAIL", reason=None)
    return result


def _evidence(c, root, project, job, item, version, attempt, generation, run, resource, build, digest, base, now, actions):
    rows = c.execute("""SELECT o.artifact_id,o.action_id,o.role,o.media_type,o.object_key,o.content_hash,
            o.byte_length,o.stored_at,a.dispatch_state,a.outcome_known,a.case_version_id
        FROM artifact_objects o JOIN artifact_refs r ON r.project_id=o.project_id AND r.artifact_id=o.artifact_id
            AND r.attempt_id=o.attempt_id AND r.action_id=o.action_id
        LEFT JOIN actions a ON a.project_id=o.project_id AND a.attempt_id=o.attempt_id AND a.action_id=o.action_id
        WHERE o.project_id=? AND o.job_id=? AND o.owner_kind='ITEM' AND o.owner_id=? AND o.attempt_id=?
          AND o.generation=? AND o.status='ready' AND o.acked=1 AND o.custody='stored'
          AND (o.role='after' OR (o.role='log' AND o.action_id=?))""",
        (project, job, item, attempt, generation, "prepare-" + attempt)).fetchall()
    frames, proofs = {}, []
    for artifact, action, role, media, key, sha, size, stamp, state, known, observed_version in rows:
        if role == "log":
            body = _object(root, (key, sha, size, stamp), now)
            if body and media == "text/plain":
                proof = json.loads(body)
                expected = dict(ci_run_id=run, build_id=build, verified_apk=digest, resource_id=resource,
                                attempt_id=attempt, generation=generation, state="observed", operation="app_prepare",
                                reset="cleared")
                proofs.append(all(proof.get(k) == v for k, v in expected.items()) and
                              proof.get("install") in ("install_if_needed", "already_installed"))
        elif (action in actions and state == "observed" and known == 1
              and observed_version == version and media == "image/png"):
            body = _object(root, (key, sha, size, stamp), now)
            if body and _valid_png(body):
                frames.setdefault(action, []).append(dict(artifact_id=artifact, sha256=sha,
                    url=base + "/artifacts/" + str(UUID(artifact))))
    return frames, proofs == [True]


def report(c, root, scope, run, origin):
    project = str(scope.project)
    base = f"{origin}/ui/projects/{project}"
    state, digest, build, commit, github, count, deadline, worker = c.execute("""
        SELECT state,apk_hash,build_id,commit_sha,github_run_id,item_count,deadline,worker_id
        FROM ci_runs WHERE scope_hash=? AND project_id=? AND run_id=?""", (scope.key,project,run)).fetchone()
    cases = execution_cases(c, root, project, run, run, str(scope.resource), digest, build, worker, base,
                            active_approvals(c, scope))
    deployable = state == "finished" and len(cases) == count and all(x["passed"] for x in cases)
    status = {"active": "running" if any(x["status"] != "queued" for x in cases) else "queued",
              "finished": "passed" if deployable else "failed", "timed_out": "timed_out"}[state]
    return dict(run_id=run, status=status, deployable=deployable, apk_sha256=digest.removeprefix("sha256:"),
                commit_sha=commit, **run_identity(github), deadline=deadline, cases=cases,
                result_url=base + "/executions/" + run)


def execution_cases(c, root, project, execution, run, device, digest, build, worker, base, approvals,
                    *, candidate=None):
    rows = c.execute("""SELECT r.case_run_id,r.case_id,r.case_version_id,v.definition_json,v.settings_json,
            j.job_id,j.status,j.limits,f.core_result,a.attempt_id,a.generation,a.physical_key_id,
            cr.worker_id,fin.response_body
        FROM case_runs r JOIN case_versions v ON v.project_id=r.project_id AND v.version_id=r.case_version_id
        JOIN jobs j ON j.project_id=r.project_id AND j.case_run_id=r.case_run_id
        LEFT JOIN item_finalizations f ON f.project_id=r.project_id AND f.case_run_id=r.case_run_id
        LEFT JOIN attempts a ON a.project_id=j.project_id AND a.job_id=j.job_id AND a.generation=(
            SELECT MAX(x.generation) FROM attempts x WHERE x.project_id=j.project_id AND x.job_id=j.job_id)
        LEFT JOIN claim_receipts cr ON cr.project_id=a.project_id AND cr.attempt_id=a.attempt_id
        LEFT JOIN attempt_finish_requests fin ON fin.project_id=a.project_id AND fin.attempt_id=a.attempt_id
            AND fin.worker_id=cr.worker_id
        WHERE r.project_id=? AND r.execution_id=? ORDER BY r.rowid""", (project,execution)).fetchall()
    now = datetime.now(timezone.utc)
    cases = []
    for item, case, version, definition, settings, job, status, raw, core, attempt, gen, resource, owner, finished in rows:
        entry = dict(case_run_id=item, case_id=case, case_version_id=version, status=status, result=core,
                     result_url=base + "/case-runs/" + item, assertions=[], installation_verified=False, passed=False)
        cases.append(entry)
        try:
            checks = required_checks(json.loads(definition))
            bindings = json.loads(settings).get("verifier_bindings", [])
            policy = bindings[0]["method"] if len(bindings) == 1 else "unconfigured"
            limits = json.loads(raw)
            entry["approval_valid"] = (limits.get("approval_id"), case, version) in approvals
            results, frames = [], {}
            if attempt:
                results = c.execute("""SELECT check_id,action_id,status,method,expected_snapshot,reason,
                    sanitized_observed,artifact_refs FROM check_results WHERE project_id=? AND attempt_id=?""",
                    (project,attempt)).fetchall()
                frames, proof = _evidence(c, root, project, job, item, version, attempt, gen, run, resource,
                                           build, digest, base, now, {r[1] for r in results})
                pin = limits["ci" if candidate is None else "feature"]
                entry["installation_verified"] = (proof and worker == owner and resource == device
                    and limits["build_hash"] == digest and limits["build_id"] == build and pin["run_id"] == run
                    and (candidate is None or pin["candidate_id"] == candidate))
            entry["assertions"] = [_assertion(c, project, attempt, x, policy, results, frames) for x in checks]
            receipt = json.loads(finished) if finished else {}
            entry["passed"] = bool(core == "PASS" and status == "completed" and receipt.get("outcome") == "completed"
                and (candidate is not None or entry["approval_valid"]) and entry["installation_verified"] and checks and len(checks) == len(results)
                and all(a["verdict"] == "PASS" for a in entry["assertions"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            entry["reason"] = "invalid_evidence"
    return cases
