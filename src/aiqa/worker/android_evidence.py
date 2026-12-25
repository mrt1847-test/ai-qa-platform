"""Construct Android step evidence and source artifacts without performing I/O."""
from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from aiqa.contracts.actions import Observation
from aiqa.worker.replay_check_coverage import RequiredCheckCoverage, coverage_log_document


def android_evidence_events(
    *,
    attempt_id: str,
    before: Observation,
    after: Observation,
    action_id: str,
    seq_base: int = 0,
    action_seq: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Build sanitized evidence events for server commit. No raw-handle fields."""

    events: list[dict[str, Any]] = []
    for offset, phase, obs in ((1, "before", before), (2, "after", after)):
        seq = seq_base + offset
        detail_body: dict[str, object] = {
            "phase": phase,
            "action_id": action_id,
            "sanitized": True,
            "review_pending": True,
            "png_sha256": "sha256:" + hashlib.sha256(obs.png).hexdigest(),
        }
        if action_seq is not None:
            detail_body["action_seq"] = action_seq
        detail = json.dumps(detail_body, separators=(",", ":"), sort_keys=True)
        body = detail.encode("utf-8")
        payload = f"{seq}\n".encode("utf-8") + body
        events.append(
            {
                "event_id": str(uuid4()),
                "attempt_id": attempt_id,
                "local_seq": seq,
                "captured_at": obs.captured_at,
                "event_type": "action.observed",
                "minimum_facts": "{}",
                "payload_hash": "sha256:" + hashlib.sha256(payload).hexdigest(),
                "body_hash": "sha256:" + hashlib.sha256(body).hexdigest(),
                "detail_payload": detail,
            }
        )
    return tuple(events)


def android_evidence_artifacts(
    *,
    attempt_id: str,
    action_id: str,
    before: Observation,
    after: Observation | None,
    action_seq: int | None = None,
    owner_kind: str = "REC",
    check_coverage: tuple[RequiredCheckCoverage, ...] = (),
    include_observation_text: bool = True,
    failure: str = "",
    save_after: bool = True,
) -> tuple[dict[str, Any], ...]:
    """Build sanitized before/after PNG and action log bodies for evidence commit.

    Recording evidence is owned by the recording (``REC``); replay evidence by the case run (``ITEM``).
    """

    if after is None and (owner_kind != "ITEM" or not failure):
        raise ValueError("after capture missing")
    parts: list[dict[str, Any]] = []
    prefix = "" if action_seq is None else f"a{action_seq}-"
    for phase, obs in (("before", before), ("after", after)):
        if obs is None or (phase == "after" and not save_after):
            continue
        digest = "sha256:" + hashlib.sha256(obs.png).hexdigest()
        parts.append(
            {
                "filename": f"{prefix}{phase}.png",
                "media_type": "image/png",
                "declared_hash": digest,
                "declared_length": len(obs.png),
                "body_b64": base64.b64encode(obs.png).decode("ascii"),
                "role": phase,
                "owner_kind": owner_kind,
                "attempt_id": attempt_id,
                "action_id": action_id,
            }
        )
    log_text = "\n".join(
        item
        for item in (
            f"action_id={action_id}",
            None if action_seq is None else f"action_seq={action_seq}",
            f"before={before.captured_at}",
            f"after={after.captured_at}" if after is not None else None,
            f"failure={failure}" if failure else None,
            before.stdout if include_observation_text and not check_coverage else "",
            after.stdout if after and include_observation_text and not check_coverage else "",
        )
        if item
    )
    if check_coverage:
        log_text += "\nverification=" + json.dumps(coverage_log_document(check_coverage),
            ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    log_body = log_text.encode("utf-8")
    parts.append(
        {
            "filename": f"{prefix}action.log",
            "media_type": "text/plain",
            "declared_hash": "sha256:" + hashlib.sha256(log_body).hexdigest(),
            "declared_length": len(log_body),
            "body_b64": base64.b64encode(log_body).decode("ascii"),
            "role": "log",
            "owner_kind": owner_kind,
            "attempt_id": attempt_id,
            "action_id": action_id,
        }
    )
    return tuple(parts)


def android_source_artifact(*, attempt_id: str, action_mapping: str) -> dict[str, Any]:
    """Recording `source` evidence: the sealed action mapping that the replay package compiles from."""

    body = action_mapping.encode("utf-8")
    return {
        "filename": "source-mapping.log",
        "media_type": "text/plain",
        "declared_hash": "sha256:" + hashlib.sha256(body).hexdigest(),
        "declared_length": len(body),
        "body_b64": base64.b64encode(body).decode("ascii"),
        "role": "source",
        "owner_kind": "REC",
        "attempt_id": attempt_id,
    }


# Per-step server commit. Returns the evidence-commit ACK dict (contiguous_seq, prefix_hash, …).
StepEvidenceCommit = Callable[..., dict[str, Any]]
