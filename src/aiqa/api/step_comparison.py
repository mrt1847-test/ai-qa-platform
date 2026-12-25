"""Resolve the claimed source and render annotations without guessing by screen order."""
from dataclasses import replace
import json
from types import SimpleNamespace
from uuid import UUID

from aiqa.contracts.check_evidence import FINDINGS, valid_box
from aiqa.recording.action_evidence_display import describe_command
from aiqa.store.replay_check_results import load_replay_check_source


def replay_steps(connection, project, selection):
    if selection.owner_kind != "ITEM":
        return {}, {}
    row = connection.execute("""
        SELECT j.job_id,t.generation,m.recording_id,m.manifest_id,m.body_hash,p.body_hash,p.package_id
        FROM attempts t JOIN jobs j ON j.project_id=t.project_id AND j.job_id=t.job_id
        JOIN case_runs r ON r.project_id=j.project_id AND r.case_run_id=j.case_run_id
        JOIN case_versions v ON v.project_id=r.project_id AND v.case_id=r.case_id AND v.version_id=r.case_version_id
        JOIN replay_packages p ON p.project_id=v.project_id AND p.package_id=v.replay_package_id AND p.case_id=r.case_id
        JOIN recording_manifests m ON m.project_id=p.project_id AND m.manifest_id=p.source_manifest_id
            AND m.body_hash=p.source_manifest_hash AND m.case_id=p.case_id
        WHERE j.project_id=? AND t.attempt_id=? AND r.case_run_id=? AND j.purpose IN ('trial','regression')
        """, (str(project), selection.attempt_id, selection.owner_id)).fetchone()
    if row is None:
        return {}, {}
    try:
        owner = SimpleNamespace(project_id=project, job_id=UUID(row[0]), generation=row[1],
                                attempt_id=selection.attempt_id)
        source = load_replay_check_source(connection, owner)
        if (source is None or source.context["owner_id"] != selection.owner_id
                or (source.native.manifest_id, source.native.manifest_hash, source.native.package_hash,
                    source.native.package_id) != tuple(row[3:])):
            return {}, {}
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return {}, {}
    steps = source.native.steps
    base = "replay-" + selection.attempt_id
    mapping = {base + ("" if len(steps) == 1 else f"-{i}"): (row[2], step)
               for i, step in enumerate(steps, 1)}
    return mapping, dict(source.binding.targets) if source.binding else {}


def recording_attempt(connection, project, recording, action_ids):
    """Mobile action IDs are unique model calls. Never fall back to the latest attempt."""
    matches = connection.execute("""
        SELECT DISTINCT a.attempt_id,a.action_id FROM actions a
        JOIN attempts t ON t.project_id=a.project_id AND t.attempt_id=a.attempt_id
        JOIN jobs j ON j.project_id=t.project_id AND j.job_id=t.job_id
        WHERE a.project_id=? AND j.recording_id=? AND j.purpose='recording'
            AND a.dispatch_state='observed'""", (str(project), recording)).fetchall()
    attempts = {attempt for attempt, action in matches if action in action_ids}
    return next(iter(attempts)) if len(attempts) == 1 else None


def replay_detail(detail, step, state, log):
    confirmed = state in {"observed", "acknowledged"}
    detail = describe_command(detail, step.action, step.width, step.height,
                              "저장된 명령", confirmed=confirmed)
    detail = replace(detail, label=f"{step.line} · {detail.action_name}",
                     geometry=f"{step.width} × {step.height}px · 회전 {step.rotation}°")
    if step.action.kind == "text":
        detail = replace(detail, notice="입력값은 표시하지 않습니다.")
    failures = {line[8:] for line in log.splitlines() if line.startswith("failure=")}
    if failures & {"loading_timeout", "after_loading_timeout"}:
        notice = ("입력 후 화면이 제한 시간 안에 안정되지 않았습니다." if confirmed
                  else "대기 시간 안에 녹화 대상과 일치하는 화면을 찾지 못해 입력하지 않았습니다.")
        detail = replace(detail, state_label="요소 대기 시간 초과", notice=notice)
    elif "ambiguous_dispatch" in failures:
        detail = replace(detail, notice="입력 전달 여부를 확인하지 못했습니다. 입력을 다시 보내지 않았습니다.")
    elif "after_evidence_missing" in failures:
        detail = replace(detail, notice="입력 후 화면을 받지 못해 동작 결과를 확인할 수 없습니다.")
    elif "replay_rejected" in failures:
        detail = replace(detail, notice="실행 환경이나 명령 검증 단계에서 재생이 중단됐습니다.")
    return detail


REASONS = {
    "exact_text_match": "XML 텍스트가 기대값과 정확히 일치합니다.",
    "text_mismatch": "XML 텍스트가 기대값과 다릅니다.",
    "state_match": "XML 속성이 기대 상태와 일치합니다.",
    "state_mismatch": "XML 속성이 기대 상태와 다릅니다.",
    "target_ambiguous": "같은 ID의 요소가 여러 개입니다.",
    "target_unavailable": "요소의 값을 읽을 수 없습니다.",
    "target_redacted": "보호된 요소라 값을 확인할 수 없습니다.",
    "target_missing": "대상 요소를 찾지 못했습니다.",
    "loading_timeout": "대기 시간 안에 검증 대상이 준비되지 않았습니다.",
    "hierarchy_unavailable": "해당 앱의 UI 트리를 읽을 수 없습니다.",
    "logical_step_mapping_missing": "검증할 단계가 녹화 동작에 연결되지 않았습니다.",
    "deterministic_subject_missing": "검증할 요소 ID가 연결되지 않았습니다.",
    "verifier_policy_missing": "검증 방법이 지정되지 않았습니다.",
    "verifier_not_connected": "화면 검증 모델에 연결되지 않았습니다.",
    "provider_response_invalid": "화면 검증 응답을 해석할 수 없습니다.",
    "ai_visual_satisfied": "화면에서 기대 조건이 충족된 것으로 판정했습니다.",
    "ai_visual_violated": "화면에서 기대 조건과 다른 결과를 확인했습니다.",
    "ai_visual_unknown": "화면으로 기대 조건을 확인하기 어렵습니다.",
    "ai_visual_insufficient_evidence": "관찰 근거가 없거나 판정과 일치하지 않아 확인이 필요합니다.",
}


def referenced_ids(row):
    try:
        ids = json.loads(row[7])
        if type(ids) is list and all(isinstance(item, str) for item in ids):
            return ids
    except (ValueError, TypeError, RecursionError):
        pass
    return ()


def check_view(row, index, target, after, digest):
    _, status, reason, check_id, method, expected, observed, refs, stamp = row
    visual = method == "ai_visual" or reason.startswith("ai_visual_")
    result = dict(index=index, check_id=check_id, status=status, reason=REASONS.get(reason, reason),
                  method="AI 화면 검증" if visual else "XML 요소 검증" if target else "요소 검증" if method == "deterministic" else "검증 방식 미지정",
                  expected=expected, target="" if visual else target, stamp=stamp,
                  artifact="", findings=[], markers=[])
    if reason in {"state_match", "state_mismatch"} and expected.endswith(("=true", "=false")):
        field, value = expected.rsplit("=", 1)
        flag = (value == "true") == (reason == "state_match")
        result["findings"].append(f"확인한 상태 · {field}={str(flag).lower()}")
    try:
        if not after.artifact_id or after.artifact_id not in referenced_ids(row):
            return result
        result["artifact"] = after.artifact_id
        if not observed or len(observed) > 8192 or after.state != "stored":
            return result
        doc = json.loads(observed)
        if type(doc) is not dict or doc.get("image_hash") != digest:
            return result
        if visual and doc["source"] == "visual":
            if (doc.get("action_id") != row[0] or doc.get("check_id") != check_id
                    or doc.get("space") != "normalized_1000"):
                return result
            for fact in doc["findings"][:5]:
                if fact["subject"] in expected and fact["finding"] in FINDINGS:
                    result["findings"].append(f'{fact["subject"]} · {FINDINGS[fact["finding"]]}')
                    if fact["finding"] == "absent" and fact.get("complete") is True and fact.get("search_bounds") == [0,0,1000,1000]:
                        result["findings"].append("전체 화면 탐색 완료")
                    elif valid_box(fact["bounds"], [1000,1000]):
                        result["markers"].append(dict(kind="box", bounds=fact["bounds"],
                                                      index=index, size=[1000,1000], normalized=True))
        elif (target and doc["source"] == "xml" and doc["resource_id"] == target
              and valid_box(doc["bounds"], doc["size"])):
            result["markers"].append(dict(kind="box", bounds=doc["bounds"], index=index, size=doc["size"]))
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    return result


def recovery_view(connection, project, run):
    from aiqa.store.healing import recovery_history
    from aiqa.healing.proposals import recovery_stage
    history = recovery_history(connection, project, run)
    if not history:
        return None
    params = (str(project), str(run), history['attempt'])
    # The failed lookup and the later, actually observed input have separate evidence.
    moved = False
    lookup = history['action'] or ''
    if (history['decision'] == 'same_target' and history['original'] == 'layout_shift'
            and lookup.startswith('replay-' + history['attempt']) and lookup.endswith('-lookup')):
        original = lookup.removesuffix('-lookup')
        moved = connection.execute("""SELECT 1 FROM actions
            WHERE project_id=? AND attempt_id=? AND action_id=? AND dispatch_state='observed'
            AND outcome_known=1""", (params[0], params[2], original)).fetchone() is not None
        if moved:
            history['action'] = original
    frames = connection.execute("""SELECT DISTINCT o.role FROM artifact_objects o
        JOIN artifact_refs r ON r.project_id=o.project_id AND r.artifact_id=o.artifact_id
             AND r.action_id=o.action_id AND r.attempt_id=o.attempt_id
        WHERE o.project_id=? AND o.owner_kind='ITEM' AND o.owner_id=? AND o.attempt_id=?
        AND o.action_id=? AND o.acked=1 AND o.custody='stored' AND o.status='ready'
        AND o.role IN ('before','after')""", (*params, history['action'])).fetchall()
    rows = connection.execute("""SELECT v.definition_json, c.check_id,c.status
        FROM case_runs i JOIN case_versions v ON v.project_id=i.project_id
        AND v.version_id=i.case_version_id AND v.case_id=i.case_id
        LEFT JOIN check_results c ON c.project_id=i.project_id AND c.attempt_id=?
        WHERE i.project_id=? AND i.case_run_id=?""", (params[2],*params[:2])).fetchall()
    from aiqa.healing.proposals import all_required_satisfied
    complete = bool(rows) and all_required_satisfied(json.loads(rows[0][0]), [
        (key, status) for _, key, status in rows])
    history['paired'] = {r[0] for r in frames} == {'before','after'}
    applied = history['override'] or (moved and history['paired'])
    history['stage'] = recovery_stage(applied,history['decision'],history['final'],complete)
    return history
