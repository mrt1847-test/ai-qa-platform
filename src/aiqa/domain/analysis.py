"""Append-only analysis notes. This does not change a stored verdict or open a device."""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID, uuid4

from aiqa.domain.projects import next_commit_seq
from aiqa.store.models import Actor, Transaction

_STATUSES = {"unclassified", "in_progress", "resolved"}
_CLASSES = {"product", "automation", "environment", "data", "unclassified"}
_KINDS = {"analysis", "dissent"}


class AnalysisRejected(Exception):
    """The analysis note cannot be stored."""


class AnalysisConflict(Exception):
    """The same key arrived with a different body."""


class AnalysisMissing(Exception):
    """The case run is not in this project."""


@dataclass(frozen=True, slots=True)
class AnalysisRecord:
    record_id: UUID
    case_run_id: UUID
    status: str
    classification: str
    assignee: str
    comment: str
    issue_url: str
    record_kind: str
    prior_record_id: str
    commit_seq: int
    issue_created: bool
    reason_code: str = ""
    retry_policy: str = ""


@dataclass(frozen=True, slots=True)
class AnalysisPage:
    items: tuple[AnalysisRecord, ...]
    next_cursor: str | None


def list_analysis_records(tx: Transaction, actor: Actor, project_id: UUID, case_run_id: UUID) -> AnalysisPage:
    """Return the appended notes for one item."""

    _scope(actor, project_id)
    _require_run(tx, project_id, case_run_id)
    rows = tx.connection.execute(
        """
        SELECT record_id, body, commit_seq
        FROM analysis_records
        WHERE project_id = ? AND case_run_id = ?
        ORDER BY commit_seq, record_id
        """,
        (str(project_id), str(case_run_id)),
    ).fetchall()
    return AnalysisPage(tuple(_record(case_run_id, row) for row in rows), None)


def append_analysis_record(
    tx: Transaction, actor: Actor, project_id: UUID, case_run_id: UUID, payload: dict[str, object], request_key: str
) -> tuple[AnalysisRecord, bool]:
    """Append one note. The same key and body return the stored note."""

    _scope(actor, project_id)
    if request_key.strip() == "":
        raise AnalysisRejected("idempotency key is required")
    _require_run(tx, project_id, case_run_id)
    fields = _fields(payload)
    body_hash = _hash(fields)
    stored = _stored_key(tx, project_id, case_run_id, request_key)
    if stored is not None:
        if stored[1] != body_hash:
            raise AnalysisConflict("idempotency body does not match")
        return stored[0], True
    if fields["record_kind"] == "dissent":
        prior = fields["prior_record_id"]
        found = tx.connection.execute(
            """
            SELECT 1 FROM analysis_records
            WHERE project_id = ? AND case_run_id = ? AND record_id = ?
            """,
            (str(project_id), str(case_run_id), prior),
        ).fetchone()
        if found is None:
            raise AnalysisRejected("prior analysis is missing")
    record_id = uuid4()
    commit_seq = next_commit_seq(tx, project_id)
    body = json.dumps({**fields, "idempotency_key": request_key, "body_hash": body_hash}, ensure_ascii=False)
    tx.connection.execute(
        """
        INSERT INTO analysis_records (project_id, record_id, case_run_id, commit_seq, body)
        VALUES (?, ?, ?, ?, ?)
        """,
        (str(project_id), str(record_id), str(case_run_id), commit_seq, body),
    )
    return _from_fields(record_id, case_run_id, fields, commit_seq), False


def read_original_verdict(tx: Transaction, project_id: UUID, case_run_id: UUID) -> str:
    """Read the stored QA result. Analysis does not rewrite it."""

    row = tx.connection.execute(
        """
        SELECT core_result, content_hash FROM item_finalizations
        WHERE project_id = ? AND case_run_id = ?
        """,
        (str(project_id), str(case_run_id)),
    ).fetchone()
    return "" if row is None else str(row[0])


def _fields(payload: dict[str, object]) -> dict[str, str]:
    status = payload.get("status")
    classification = payload.get("classification")
    assignee = payload.get("assignee")
    comment = payload.get("comment")
    issue_url = payload.get("issue_url", "")
    record_kind = payload.get("record_kind", "analysis")
    prior = payload.get("prior_record_id", "")
    if status not in _STATUSES or classification not in _CLASSES or record_kind not in _KINDS:
        raise AnalysisRejected("analysis value is invalid")
    if type(assignee) is not str or assignee.strip() == "":
        raise AnalysisRejected("assignee is required")
    if type(comment) is not str or comment.strip() == "":
        raise AnalysisRejected("comment is required")
    if type(issue_url) is not str or type(prior) is not str:
        raise AnalysisRejected("analysis value is invalid")
    if issue_url.strip() != "" and not (issue_url.startswith("http://") or issue_url.startswith("https://")):
        raise AnalysisRejected("issue url is invalid")
    if record_kind == "dissent" and prior.strip() == "":
        raise AnalysisRejected("prior analysis is missing")
    extra = {}
    if 'reason_code' in payload or 'retry_policy' in payload:
        code, retry = payload.get('reason_code'), payload.get('retry_policy')
        if (type(code) is not str or code not in FAILURE_TYPES or
                retry not in ('after_fix', 'manual', 'do_not_retry')):
            raise AnalysisRejected("invalid reason or retry policy")
        extra = dict(reason_code=code,retry_policy=retry)
    return {
        **extra,
        "status": str(status),
        "classification": str(classification),
        "assignee": assignee.strip(),
        "comment": comment,
        "issue_url": issue_url.strip(),
        "record_kind": str(record_kind),
        "prior_record_id": prior.strip(),
    }


def _stored_key(
    tx: Transaction, project_id: UUID, case_run_id: UUID, request_key: str
) -> tuple[AnalysisRecord, str] | None:
    rows = tx.connection.execute(
        """
        SELECT record_id, body, commit_seq FROM analysis_records
        WHERE project_id = ? AND case_run_id = ?
        """,
        (str(project_id), str(case_run_id)),
    ).fetchall()
    for row in rows:
        parsed = _body(str(row[1]))
        if parsed.get("idempotency_key") == request_key:
            return _record(case_run_id, row), str(parsed.get("body_hash", ""))
    return None


def _record(case_run_id: UUID, row: tuple[object, ...]) -> AnalysisRecord:
    parsed = _body(str(row[1]))
    return _from_fields(UUID(str(row[0])), case_run_id, parsed, int(row[2]))


def _from_fields(record_id: UUID, case_run_id: UUID, fields: dict[str, str], commit_seq: int) -> AnalysisRecord:
    return AnalysisRecord(
        record_id,
        case_run_id,
        fields.get("status", ""),
        fields.get("classification", ""),
        fields.get("assignee", ""),
        fields.get("comment", ""),
        fields.get("issue_url", ""),
        fields.get("record_kind", "analysis"),
        fields.get("prior_record_id", ""),
        commit_seq,
        False,
        fields.get("reason_code",""),
        fields.get("retry_policy",""),
    )


def _body(raw: str) -> dict[str, str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AnalysisRejected("analysis record is invalid") from exc
    if type(parsed) is not dict:
        raise AnalysisRejected("analysis record is invalid")
    return {str(key): value for key, value in parsed.items() if type(value) is str}


def _hash(fields: dict[str, str]) -> str:
    return json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _require_run(tx: Transaction, project_id: UUID, case_run_id: UUID) -> None:
    row = tx.connection.execute(
        "SELECT 1 FROM case_runs WHERE project_id = ? AND case_run_id = ?",
        (str(project_id), str(case_run_id)),
    ).fetchone()
    if row is None:
        raise AnalysisMissing("case run is missing")


def _scope(actor: Actor, project_id: UUID) -> None:
    if actor.project_scope != project_id:
        raise AnalysisRejected("project scope does not match")


# A suspected product defect is a review suggestion, never an automatic verdict.
FAILURE_TYPES = {
    'PRODUCT_BUG': ('product', '제품 결함 의심', False),
    'ASSERTION_FAILED': ('unclassified', '기대 결과 불일치', False),
    'ELEMENT_NOT_FOUND': ('automation', '요소 탐색 실패', True),
    'UI_CHANGED': ('automation', '화면 변경 가능성', False),
    'NETWORK_ERROR': ('environment', '네트워크 오류', True),
    'DEVICE_ERROR': ('environment', '기기 오류', False),
    'MODEL_ERROR': ('environment', '모델 오류', True),
    'TEST_DATA_ERROR': ('data', '테스트 데이터 오류', False),
    'PRECONDITION_FAILED': ('data', '사전조건 미충족', False),
    'INCONCLUSIVE': ('unclassified', '판단 근거 부족', False),
}
_FAILURE_REASONS = {
    'PRODUCT_BUG': {'required_product_field_absent'},
    'ASSERTION_FAILED': {'text_mismatch','state_mismatch','ai_visual_violated','check_failed'},
    'ELEMENT_NOT_FOUND': {'target_missing','target_not_found','target_unavailable'},
    'UI_CHANGED': {'layout_shift','target_changed','target_ambiguous','viewport_mismatch','target_mismatch'},
    'NETWORK_ERROR': {'network_error','network_timeout'},
    'DEVICE_ERROR': {'device_error','hierarchy_unavailable','row_reset_failed','lost','crash'},
    'MODEL_ERROR': {'model_error','verifier_not_connected','provider_response_invalid','verifier_response_invalid'},
    'TEST_DATA_ERROR': {'dataset_input_mismatch','dataset_expired'},
    'PRECONDITION_FAILED': {'build_unverified','build_mismatch','case_context_invalid','precondition_failed','row_isolation_unavailable'},
}


def classify_failure(reason):
    code = next((code for code, reasons in _FAILURE_REASONS.items() if reason in reasons), 'INCONCLUSIVE')
    group, label, retry = FAILURE_TYPES[code]
    return dict(code=code, classification=group, label=label, retry=retry,
                reason=reason if code != 'INCONCLUSIVE' else '')


def failure_suggestion(tx, actor, project_id, run):
    from aiqa.contracts.diagnostics import read_diagnostics
    _scope(actor, project_id)
    result = read_original_verdict(tx, project_id, run)
    if result not in ('FAIL', 'INCONCLUSIVE', 'BLOCKED'):
        return None
    row = tx.connection.execute("""
        SELECT a.attempt_id,c.check_id,c.reason,t.response_body,f.finish_reason,c.action_id,c.status
        FROM jobs j LEFT JOIN attempts a ON a.project_id=j.project_id AND a.job_id=j.job_id
        LEFT JOIN check_results c ON c.project_id=a.project_id AND c.attempt_id=a.attempt_id
             AND c.status IN ('violated','unknown','not_run')
        LEFT JOIN attempt_finish_requests t ON t.project_id=a.project_id AND t.attempt_id=a.attempt_id
        LEFT JOIN job_finish_facts f ON f.project_id=j.project_id AND f.job_id=j.job_id
        WHERE j.project_id=? AND j.case_run_id=?
        ORDER BY a.generation DESC, CASE WHEN c.status='violated' THEN 0 ELSE 1 END,
                 c.check_id, t.created_at DESC LIMIT 1""", (str(project_id),str(run))).fetchone()
    if not row:
        return classify_failure('')
    attempt, check, reason, raw, finish, action, status = row
    stop = read_diagnostics(raw).get('stop')
    if status != 'violated' and (finish or stop and stop != 'check_failed'):
        return dict(classify_failure(finish or stop), attempt=attempt)
    return dict(classify_failure(reason or stop or ''), attempt=attempt, check=check, action=action)
