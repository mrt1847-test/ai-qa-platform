"""Read-only, version-scoped rows for the recording and case-run drawers."""
import json
from datetime import datetime, timezone
from uuid import UUID

from aiqa.api.artifacts import EvidenceViewerSelection, _viewer
from aiqa.recording.check_bindings import (
    BindingNotFound, BindingRejected, load_check_binding_context, load_runtime_check_binding_pin,
)


def recording_detail(db, root, project, case, selected):
    from aiqa.api.recordings import _recording_attempt

    owner = db.execute("""SELECT name, latest_draft_version_id, archived_at FROM automation_cases
        WHERE project_id=? AND case_id=?""", (str(project), str(case))).fetchone()
    if not owner:
        return None
    history = db.execute("""SELECT r.recording_id, r.input_case_version_id, r.completion_status, v.revision
        FROM recordings r JOIN case_versions v ON v.project_id=r.project_id
          AND v.case_id=r.case_id AND v.version_id=r.input_case_version_id
        WHERE r.project_id=? AND r.case_id=? ORDER BY r.rowid DESC""",
        (str(project), str(case))).fetchall()
    recording = selected or (history[0][0] if history else "")
    versions = {row[0]: row[1] for row in history}
    if recording and recording not in versions:
        return None
    attempt = _recording_attempt(db, project, UUID(recording)) if recording else ""
    actions = ()
    if attempt:
        selection = EvidenceViewerSelection("REC", recording, attempt, "")
        actions = _viewer(db, root, project, selection, datetime.now(timezone.utc)).actions
    return dict(project_id=str(project), case_id=str(case), case_name=owner[0], archived=bool(owner[2]),
                history=history, recording_id=recording, selected_attempt_id=attempt,
                **step_detail(db, project, case, versions.get(recording, owner[1]), actions, recording))


def _instructions(db, project, recording, package, definition):
    # A logical step can span multiple inputs. Only an explicit boundary connects
    # its instruction to an action. Do not pair by ordinal or by current TC head.
    try:
        if recording:
            bindings = load_check_binding_context(db, project, UUID(recording))["bindings"]
        elif package:
            pin = load_runtime_check_binding_pin(db, project, package)
            bindings = pin["bindings"] if pin else {}
        else:
            return {}
        logical = {s["id"]: s for s in definition.get("steps", [])}
        return {b["after_action_id"]: logical[b["step_id"]]
                for b in bindings.get("step_boundaries", []) if b["step_id"] in logical}
    except (BindingNotFound, BindingRejected, KeyError, TypeError, ValueError, RecursionError):
        return {}


def describe_input(detail):
    mark = detail.marker
    if mark:
        x, y = mark["x"], mark["y"]
        w, h = mark["size"]
        side = ("왼쪽", "가운데", "오른쪽")[min(2, 3*x//w)]
        height = ("상단", "중단", "하단")[min(2, 3*y//h)]
        if mark["kind"] == "tap":
            return f"화면 {height} {side} 지점을 탭합니다."
        dx, dy = mark["x2"]-x, mark["y2"]-y
        direction = ("오른쪽" if dx > 0 else "왼쪽") if abs(dx) > abs(dy) else ("아래" if dy > 0 else "위")
        return f"화면 {height} {side}에서 {direction} 방향으로 스와이프합니다."
    if detail.action_name == "텍스트 입력":
        return "선택한 입력란에 텍스트를 입력합니다."
    if detail.action_name == "키 입력":
        return "뒤로 가기 키를 누릅니다." if "뒤로가기" in detail.command_summary else "기기 키를 누릅니다."
    return detail.command_summary


def describe_check(kind, expected):
    if kind == "visual":
        return f"화면에서 다음 조건이 충족되는지 확인합니다. {expected}"
    if kind == "text":
        return f"화면에 ‘{expected}’ 문구가 정확히 표시되는지 확인합니다."
    return f"‘{expected}’ 조건이 충족되는지 확인합니다."


def step_detail(db, project, case, version, actions, recording=""):
    row = db.execute("""SELECT revision, definition_json, replay_package_id, settings_json
        FROM case_versions WHERE project_id=? AND case_id=? AND version_id=?""",
        (str(project), str(case), version)).fetchone()
    definition = json.loads(row[1]) if row else {}
    settings = json.loads(row[3]) if row else {}
    logical = _instructions(db, project, recording, row[2] if row else None, definition)
    final = {c["id"]: c for c in definition.get("final_expected", []) if isinstance(c, dict) and "id" in c}
    kinds = {c["id"]: c.get("kind") for s in definition.get("steps", []) if isinstance(s, dict)
             for c in s.get("expected", []) if isinstance(c, dict) and "id" in c}
    kinds.update({key: c.get("kind") for key, c in final.items()})
    steps, pending, notes = [], dict(final), []
    terminal = None
    for index, action in enumerate(actions):
        detail = action.detail
        if recording and detail.recording_turn == 'finish' and not action.checks:
            if index == len(actions)-1 and action.before.state == 'stored':
                terminal = action
            continue
        if not action.checks and (action.action_id.startswith("prepare-") or detail.command_label == "제어 기록"):
            notes.append(f"{detail.label} · {detail.state_label}")
            continue
        checks = []
        for check in action.checks:
            key = check["check_id"]
            pending.pop(key, None)
            checks.append(dict(check, final=key in final,
                               description=describe_check(kinds.get(key), check["expected"])))
        step = logical.get(action.source_action_id or action.action_id, {})
        expected, boundary, shared = [], None, False
        if recording and step:
            checked = {c["check_id"] for c in checks}
            expected = [describe_check(c["kind"], c["expected"]) for c in step.get("expected", [])
                        if c["id"] not in checked]
            # v2 stores the next observation once. Require both the explicit
            # step boundary and the digest of the frame captured at that point.
            if expected and detail.next_frame_hash and index + 1 < len(actions):
                following = actions[index + 1]
                if following.before.state == 'stored' and detail.next_frame_hash == following.detail.frame_hash:
                    boundary = following.before
                    shared = following.detail.recording_turn not in ('wait','finish')
        steps.append(dict(action=action, checks=checks, description=describe_input(detail),
                          instruction=step.get("instruction", ""), expected=expected, boundary=boundary, shared=shared))
    return dict(revision=row[0] if row else None, objective=definition.get("objective") or definition.get("raw_text", ""),
                target_kind=settings.get("target_kind", ""), steps=steps, notes=notes, terminal=terminal,
                pending=[describe_check(c.get("kind"), c.get("expected", "")) for c in pending.values()])
