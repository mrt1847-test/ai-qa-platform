"""Only approved, explicitly numbered plain-text inputs can consume row data."""
from __future__ import annotations

import re
from dataclasses import replace

from aiqa.domain.hashing import canonical_hash

_SLOT = re.compile(r"row_input_([1-9]|[1-4][0-9]|50)_([a-zA-Z][a-zA-Z0-9_]{0,47})")
_PRIVATE = re.compile(r"pass|secret|token|credential|cookie|session|auth|otp|api_?key|card|phone|email|address", re.I)
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")


def _safe(value):
    if type(value) is int:
        value = str(value)
    if (type(value) is not str or not _PLAIN.fullmatch(value)
            or re.search(r"^(?:sk-|key_)|[0-9]{10,}", value, re.I)):
        raise ValueError("invalid dataset input")
    return value


def bind_columns(definition, values, *, approved):
    bound = []
    variables = definition.get("variables", {})
    for name, recorded in variables.items():
        if not name.startswith("row_input_"):
            continue
        slot = _SLOT.fullmatch(name)
        if not approved or not slot or _PRIVATE.search(slot[2]):
            raise ValueError("invalid dataset slot")
        column = slot[2]
        private = {key.casefold() for key in definition.get('secret_refs', {})}
        if column.casefold() in private or name.casefold() in private:
            raise ValueError("private input")
        bound.append({"step": int(slot[1]), "column": column,
                      "recorded": _safe(recorded), "value": _safe(values.get(column))})
    if len({item["step"] for item in bound}) != len(bound):
        raise ValueError("duplicate dataset slot")
    return sorted(bound, key=lambda item: item["step"])


def input_hash(inputs):
    return canonical_hash({"inputs": inputs}, "canon-json-v1")


def check_inputs(inputs, digest):
    if type(inputs) is not list or not 1 <= len(inputs) <= 50 or input_hash(inputs) != digest:
        raise ValueError("dataset input pin mismatch")
    seen = set()
    for item in inputs:
        if (type(item) is not dict or set(item) != {"step", "recorded", "column", "value"}
                or type(item["step"]) is not int or item["step"] in seen
                or type(item["column"]) is not str or _PRIVATE.search(item["column"])
                or not _SLOT.fullmatch(f"row_input_{item['step']}_{item['column']}")
                or any(_safe(item[k]) != item[k] for k in ("recorded", "value"))):
            raise ValueError("dataset input invalid")
        seen.add(item["step"])


def android_inputs(lines, native, inputs):
    from aiqa.replay.android_plan import parse_mobile_agent_action
    result = {}
    for item in inputs:
        index = item["step"] - 1
        if not 0 <= index < len(lines) or native and index >= len(native.steps):
            raise ValueError("input step missing")
        action = native.steps[index].action if native else parse_mobile_agent_action(lines[index])
        if action.kind != "text" or action.text != item["recorded"]:
            raise ValueError("input step changed")
        result[index] = f"type({item['value']!r})"
    return result


def web_inputs(bundle, inputs):
    summaries = list(bundle.summaries)
    for item in inputs:
        index = item["step"] - 1
        if not 0 <= index < len(summaries):
            raise ValueError("input step missing")
        action = summaries[index]
        if not action.accepted or action.action_type != "fill" or action.value != item["recorded"]:
            raise ValueError("input step changed")
        summaries[index] = replace(action, value=item["value"])
    return replace(bundle, summaries=tuple(summaries))
