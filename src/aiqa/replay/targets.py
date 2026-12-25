"""Resolve a recorded Android target against one fixture hierarchy. This does not open a device."""

from __future__ import annotations

import json
from dataclasses import dataclass

from aiqa.contracts.actions import Observation


@dataclass(frozen=True, slots=True)
class TargetBinding:
    """A recorded resource or an approved fixed point. A scaled point is not a binding."""

    kind: str
    resource_id: str = ""
    text: str = ""
    context: str = ""
    x: int | None = None
    y: int | None = None
    approved: bool = False
    approved_rotation: int | None = None
    approved_width: int | None = None
    approved_height: int | None = None
    approved_bounds: tuple[int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class TargetResolution:
    """Whether this target may be dispatched. Blocked means the current geometry is unusable."""

    dispatched: bool
    blocked: bool
    reason: str
    matches: int


def resolve_recorded_target(binding: TargetBinding, observation: Observation) -> TargetResolution:
    """Match resource id, text, and context, or one approved point on the same geometry."""

    if binding.kind == "guess":
        return TargetResolution(False, True, "coordinate guess is not allowed", 0)
    if observation.geometry is None:
        return TargetResolution(False, True, "dimension is unknown", 0)
    if binding.kind == "coordinate":
        return _coordinate(binding, observation)
    if binding.kind != "resource":
        return TargetResolution(False, True, "target is unknown", 0)
    matches = _matches(observation.stdout, binding)
    if matches > 1:
        return TargetResolution(False, False, "target is ambiguous", matches)
    if matches == 0:
        return TargetResolution(False, False, "target is missing", 0)
    return TargetResolution(True, False, "target matched", 1)


def _coordinate(binding: TargetBinding, observation: Observation) -> TargetResolution:
    geometry = observation.geometry
    assert geometry is not None
    if not binding.approved or binding.x is None or binding.y is None:
        return TargetResolution(False, True, "coordinate is not approved", 0)
    if (
        binding.approved_width != geometry.physical_width
        or binding.approved_height != geometry.physical_height
        or binding.approved_rotation != geometry.rotation
        or binding.approved_bounds != geometry.content_bounds
    ):
        return TargetResolution(False, True, "dimension changed", 0)
    if geometry.transform != "identity":
        return TargetResolution(False, True, "coordinate guess is not allowed", 0)
    left, top, right, bottom = geometry.content_bounds
    if binding.x < left or binding.x > right or binding.y < top or binding.y > bottom:
        return TargetResolution(False, True, "coordinate is outside", 0)
    return TargetResolution(True, False, "coordinate matched", 1)


def _matches(raw: str, binding: TargetBinding) -> int:
    try:
        parsed = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return 0
    if type(parsed) is not dict or type(parsed.get("nodes")) is not list:
        return 0
    count = 0
    for item in parsed["nodes"]:
        if type(item) is not dict:
            continue
        if item.get("resource_id") == binding.resource_id and item.get("text") == binding.text and item.get("context") == binding.context:
            count += 1
    return count


class TargetMismatch(ValueError):
    """A structural mismatch never authorizes a pixel fallback or another input."""


def resolve_bound_tap(step, frame, package):
    from dataclasses import replace
    from aiqa.replay.android_binding import inspect_tap, geometry, box, contains, screen_state
    from aiqa.environments.android_hierarchy_xml import read_hierarchy_xml
    from aiqa.replay.readiness import target_patch_matches

    pin = step.target_binding
    geo = frame.geometry
    if not frame.capture_ok or not geo or (geo.physical_width, geo.physical_height, geo.rotation) != (
            step.width, step.height, step.rotation) or geometry(frame) != pin['geometry']:
        raise TargetMismatch('geometry_changed')
    if package != pin['package']:
        raise TargetMismatch('target_app_changed')
    state = screen_state(frame, package, closing=pin['resource'])
    if state == 'loading':
        return None
    if state != 'ready':
        raise TargetMismatch(state)
    nodes = list(read_hierarchy_xml(frame.dom.encode(), rotation=geo.rotation).iter('node'))
    key = package + ':id/' + pin['resource']
    matches = [n for n in nodes if n.get('resource-id') == key]
    if len(matches) > 1:
        raise TargetMismatch('target_ambiguous')
    if not matches:
        return None
    current = inspect_tap(frame, package, resource=pin['resource'])
    if not current:
        raise TargetMismatch('target_unavailable')
    if any(current[k] != pin[k] for k in ('role','context','mode')):
        raise TargetMismatch('target_context_changed')
    x, y, right, bottom = pin['bounds']
    nx, ny, nr, nb = current['bounds']
    dx, dy = nx-x, ny-y
    if (nr-right, nb-bottom) != (dx, dy) or (dx or dy) and pin['mode'] != 'element':
        raise TargetMismatch('fixed_target_changed')
    action = replace(step.action, x=step.action.x + dx, y=step.action.y + dy)
    if not contains(current['bounds'], action.x, action.y):
        raise TargetMismatch('target_outside_bounds')
    for n in nodes:
        if n is matches[0] or n.get('visible-to-user') == 'false':
            continue
        if contains(box(n), action.x, action.y) and (
                n.get('clickable') == 'true' or n.get('package') != package
                or n.get('class','').endswith(('Dialog', 'PopupWindow'))):
            raise TargetMismatch('target_occluded')
    return action if target_patch_matches(frame, step.readiness, dx, dy) else None
