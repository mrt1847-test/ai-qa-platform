"""CI admission and a reservation spanning normal per-case Android leases."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, NAMESPACE_URL, uuid5

from aiqa.contracts.jobs import IdempotencyKey
from aiqa.domain.executions import cancel_execution, enqueue_execution, execution_item_pins, preview_execution
from aiqa.domain.hashing import canonical_hash
from aiqa.domain.resource_readiness import resource_readiness
from aiqa.store.models import Actor, Transaction


class CiRejected(Exception):
    def __init__(self, code, status=422):
        self.code, self.status = code, status


@dataclass(frozen=True)
class Scope:
    project: UUID
    suite: UUID
    resource: UUID
    timeout: int
    signer: str = ""

    @property
    def key(self):
        return canonical_hash([str(self.project), str(self.suite), str(self.resource), self.signer], "canon-json-v1")

    @property
    def actor(self):
        return Actor(uuid5(NAMESPACE_URL, "aiqa:ci:" + self.key), self.project, False)


def configured_scope():
    cfg = os.environ
    try:
        timeout = int(cfg.get("AIQA_CI_TIMEOUT_SECONDS", "3600"))
        signer = cfg.get("AIQA_CI_SIGNER_SHA256", "").lower()
        if timeout <= 0 or timeout > 86400 or signer and not re.fullmatch("[0-9a-f]{64}", signer):
            raise ValueError()
        return Scope(UUID(cfg["AIQA_CI_PROJECT_ID"]), UUID(cfg["AIQA_CI_SUITE_VERSION_ID"]),
                     UUID(cfg["AIQA_CI_RESOURCE_ID"]), timeout, signer)
    except (KeyError, ValueError):
        raise CiRejected("ci_not_configured", 503) from None


def prior_run(c, scope, key, fingerprint):
    row = c.execute("SELECT request_hash,run_id FROM ci_runs WHERE scope_hash=? AND request_key=?",
                    (scope.key, key)).fetchone()
    if row and row[0] != fingerprint:
        raise CiRejected("idempotency_conflict", 409)
    return row[1] if row else None


def refresh_runs(c, now):
    """Called in writer transactions by admission, claim, finish and polling."""
    active = c.execute("SELECT run_id,project_id,deadline,scope_hash,item_count FROM ci_runs WHERE state='active'").fetchall()
    for run, project, deadline, scope_key, count in active:
        jobs = c.execute("""SELECT j.status FROM case_runs r JOIN jobs j
            ON j.project_id=r.project_id AND j.case_run_id=r.case_run_id
            WHERE r.project_id=? AND r.execution_id=?""", (project, run)).fetchall()
        done = len(jobs) == count and all(s in ("completed", "error", "cancelled", "lost") for s, in jobs)
        if now >= datetime.fromisoformat(deadline):
            if any(s in ("queued", "preparing", "running") for s, in jobs):
                actor = Actor(uuid5(NAMESPACE_URL, "aiqa:ci:" + scope_key), UUID(project), False)
                cancel_execution(Transaction(c), actor, UUID(run),
                    IdempotencyKey(actor.actor_id, UUID(project), "cancel_execution", "ci-timeout-" + run))
            state = "timed_out"
        elif done:
            state = "finished"
        else:
            continue
        c.execute("UPDATE ci_runs SET state=? WHERE run_id=?", (state, run))


def check_device(c, scope, now):
    from aiqa.store.queue import physical_scope_is_leased
    project, resource = str(scope.project), str(scope.resource)
    row = c.execute("""SELECT k.worker_id,k.native_id FROM physical_resource_keys k
        JOIN resource_aliases a ON a.physical_key_id=k.physical_key_id
        WHERE a.project_id=? AND k.physical_key_id=? AND a.target_kind='android'""",
        (project, resource)).fetchone()
    if not row:
        raise CiRejected("dedicated_device_unavailable", 503)
    # A new smoke may reserve the next slot behind an advisory. The normal physical
    # lease fence still blocks its actual claim until worker cleanup is acknowledged.
    waiting_for_advisory = physical_scope_is_leased(c, resource)
    if waiting_for_advisory:
        advisory = c.execute("""SELECT 1 FROM leases l JOIN pr_candidates p
            ON l.job_id IN (p.recording_job,p.trial_job)
            JOIN pr_features f ON f.feature_id=p.feature_id AND f.project_id=l.project_id
            JOIN ci_runs s ON s.run_id=f.run_id AND s.resource_id=l.physical_key_id
            WHERE l.project_id=? AND l.physical_key_id=? AND l.worker_id=? AND s.native_id=?""",
            (project,resource,row[0],row[1])).fetchone()
        if not advisory:
            raise CiRejected("device_busy",409)
    if c.execute(
            "SELECT 1 FROM ci_runs WHERE native_id=? AND state='active'", (row[1],)).fetchone():
        raise CiRejected("device_busy", 409)
    if not resource_readiness(c, scope.project, resource, "android", now=now).ready:
        raise CiRejected("worker_unavailable", 503)
    return row


def active_approvals(c, scope):
    rows = c.execute("""SELECT a.approval_id, a.case_id, a.case_version_id
        FROM suite_entries e
        JOIN approval_events a ON a.project_id=e.project_id AND a.approval_id=e.approval_id
            AND a.case_id=e.case_id AND a.case_version_id=e.case_version_id AND a.event_kind='approved'
        JOIN case_versions v ON v.project_id=a.project_id AND v.case_id=a.case_id AND v.version_id=a.case_version_id
            AND v.content_hash=a.version_hash
        WHERE e.project_id=? AND e.suite_version_id=? AND NOT EXISTS (
            SELECT 1 FROM approval_events r WHERE r.project_id=a.project_id AND r.prior_approval_id=a.approval_id
                AND r.event_kind='revoked')""", (str(scope.project), str(scope.suite)))
    return {tuple(row) for row in rows.fetchall()}


def suite_size(c, scope):
    from aiqa.replay.android_native_trace import COMPILER
    rows = c.execute("""SELECT e.case_id,e.case_version_id,e.target_kind,e.resource_id,e.approval_id,p.compiler_ref,v.definition_json,v.settings_json
        FROM suite_versions sv JOIN suites s ON s.project_id=sv.project_id AND s.suite_id=sv.suite_id
        JOIN suite_entries e ON e.project_id=sv.project_id AND e.suite_version_id=sv.suite_version_id
        LEFT JOIN case_versions v ON v.project_id=e.project_id AND v.case_id=e.case_id AND v.version_id=e.case_version_id
        LEFT JOIN replay_packages p ON p.project_id=v.project_id AND p.package_id=v.replay_package_id
        WHERE sv.project_id=? AND sv.suite_version_id=? AND s.archived_at IS NULL""",
        (str(scope.project), str(scope.suite))).fetchall()
    if not rows or len(rows) > 100:
        raise CiRejected("suite_unavailable")
    packages = set()
    approvals = active_approvals(c, scope)
    for case, version, kind, resource, approval, compiler, definition, settings in rows:
        if (kind != "android" or resource != str(scope.resource) or compiler != COMPILER
                or (approval, case, version) not in approvals):
            raise CiRejected("suite_not_eligible")
        packages.add(json.loads(settings).get("android_package"))
        checks = required_checks(json.loads(definition))
        if not checks or len({x["id"] for x in checks}) != len(checks):
            raise CiRejected("required_checks_missing")
    if len(packages) != 1 or not all(packages):
        raise CiRejected("suite_package_mismatch")
    return len(rows), packages.pop()


def required_checks(definition):
    return [x for step in definition.get("steps", []) for x in step.get("expected", [])] + definition.get("final_expected", [])


def admit(c, scope, key, fingerprint, commit, github, build):
    existing = prior_run(c, scope, key, fingerprint)
    if existing:
        return existing
    now = datetime.now(timezone.utc)
    refresh_runs(c, now)
    worker, serial = check_device(c, scope, now)
    count, package = suite_size(c, scope)
    if build.package_name != package:
        raise CiRejected("suite_package_mismatch")
    if not build.ready or not build.signer_sha256 or (scope.signer and scope.signer != build.signer_sha256):
        raise CiRejected("apk_not_verified")
    tx, actor = Transaction(c), scope.actor
    payload = dict(name="GitHub " + github + " · " + commit[:12], purpose="regression", source="suite",
                   suite_version_id=str(scope.suite), failure_policy="continue", self_healing_enabled=False,
                   build_id=str(build.build_id), exclusions=[])
    preview = preview_execution(tx, actor, scope.project, payload)
    if not preview.ready or preview.silent_exclusions or len(preview.resolved_items) != count:
        raise CiRejected("suite_not_ready")
    for item in preview.resolved_items:
        if (item.resource_id != scope.resource or not item.approval_id
                or item.limits.get("build_hash") != build.content_hash):
            raise CiRejected("suite_not_eligible")
    payload.update(preview_hash=preview.preview_hash, items=execution_item_pins(preview))
    receipt = enqueue_execution(tx, actor, scope.project, payload,
        IdempotencyKey(actor.actor_id, scope.project, "enqueue_execution", "ci-" + key))
    run, project = str(receipt.execution_id), str(scope.project)
    deadline = (now + timedelta(seconds=scope.timeout)).isoformat()
    c.execute("""INSERT INTO ci_runs(run_id,project_id,scope_hash,request_key,request_hash,github_run_id,
        commit_sha,build_id,apk_hash,suite_version_id,resource_id,worker_id,native_id,item_count,created_at,deadline,state)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active')""",
        (run, project, scope.key, key, fingerprint, github, commit, str(build.build_id), build.content_hash,
         str(scope.suite), str(scope.resource), worker, serial, count, now.isoformat(), deadline))
    for job in receipt.job_ids:
        row = c.execute("SELECT limits FROM jobs WHERE project_id=? AND job_id=?", (project, str(job))).fetchone()
        limits = json.loads(row[0])
        limits["ci"] = dict(run_id=run, deadline=deadline, reset="clear_package", worker_id=worker, serial=serial)
        c.execute("UPDATE jobs SET limits=? WHERE project_id=? AND job_id=?",
                  (json.dumps(limits, sort_keys=True), project, str(job)))
    return run
