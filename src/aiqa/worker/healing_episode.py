"""A single attempt owns its recovery request. No model keys or raw frames cross this port."""
from dataclasses import dataclass
from math import ceil, isfinite
from uuid import UUID, uuid5

from aiqa.contracts.healing import claimed_action_id
from aiqa.healing.recovery import LOCATOR_FAILURES
from aiqa.worker.healing_pin import resolve_claim_healing_pin


@dataclass(frozen=True, slots=True)
class EpisodeGrant:
    eligible: bool
    replayed: bool
    episode_id: UUID | None
    reserved_calls: int
    reserved_seconds: int


class ClaimedEpisode:
    """Never reuse a grant across claims, timeouts, or duplicate acknowledgments."""

    def __init__(self, client, claim):
        pin = resolve_claim_healing_pin(claim["snapshot"])
        if not pin.enabled or pin.policy is None:
            raise ValueError("healing disabled")
        self._http = client
        self._attempt = UUID(claim["attempt_id"])
        self._scope = {name: str(UUID(claim[name])) for name in ("project_id", "job_id", "attempt_id")}
        self._caps = pin.policy.effective_limits
        self._requested = False

    def reserve(self, *, reason, action_id, max_calls, timeout):
        if (self._requested or reason not in LOCATOR_FAILURES
                or type(max_calls) is not int or not 1 <= max_calls <= self._caps["max_model_calls_per_item"]
                or type(timeout) not in (float, int) or not isfinite(timeout)
                or not 0 < timeout <= self._caps["max_seconds"]):
            raise ValueError("invalid recovery request")
        action = str(claimed_action_id(action_id, self._attempt))
        key = str(uuid5(self._attempt, f"{action}:{reason}"))
        seconds = ceil(timeout)
        self._requested = True
        raw = self._http.reserve_healing_episode(payload={
            **self._scope, "action_id": action, "reason": reason, "request_key": key,
            "max_calls": max_calls, "max_seconds": seconds,
        }, timeout=timeout)
        if raw.get("eligible") is not True or raw.get("replayed") is not False:
            return EpisodeGrant(False, raw.get("replayed") is True, None, 0, 0)
        calls, duration = raw.get("reserved_calls"), raw.get("reserved_seconds")
        if (type(calls) is not int or not 1 <= calls <= max_calls
                or type(duration) is not int or not 1 <= duration <= seconds):
            raise ValueError("invalid episode receipt")
        return EpisodeGrant(True, False, UUID(raw["episode_id"]), calls, duration)


def corroborates(bounds, step, moved):
    """Require overlap with the approved translated element, never tap a model coordinate."""
    if (type(bounds) is not list or len(bounds) != 4 or any(type(n) is not int for n in bounds)
            or not 0 <= bounds[0] < bounds[2] <= 1000 or not 0 <= bounds[1] < bounds[3] <= 1000):
        return False
    dx, dy = moved.x - step.action.x, moved.y - step.action.y
    left, top, right, bottom = step.target_binding['bounds']
    left, top, right, bottom = left + dx, top + dy, right + dx, bottom + dy
    x1, y1, x2, y2 = (v * dim / 1000 for v, dim in zip(bounds, (step.width, step.height) * 2))
    intersection = max(0, min(right, x2) - max(left, x1)) * max(0, min(bottom, y2) - max(top, y1))
    union = (right - left) * (bottom - top) + (x2 - x1) * (y2 - y1) - intersection
    return x1 <= moved.x < x2 and y1 <= moved.y < y2 and intersection >= .6 * union


def recover_layout(handler, claim, index, action_id, moved):
    """One pre-send layout change. The final native fence still re-reads the hierarchy."""
    from dataclasses import asdict
    from aiqa.worker.android_evidence import android_evidence_artifacts
    from aiqa.worker.step_evidence import StepEvidenceCommitter
    from aiqa.worker.http_client import WorkerHttpError

    port = handler._episode
    tap = handler._tap_guard
    if (port is None or handler._recovery_attempted or tap is None or tap.last is None
            or tap.step.target_binding['mode'] != 'element'
            or handler.journal.states(action_id, claim['attempt_id']) != ('planned',)
            or handler._limits is None
            or handler.verifier_calls >= handler._limits.max_model_calls):
        return None
    handler._recovery_attempted = True
    handler.original_failure = 'layout_shift'
    handler.recovery_reason = 'recovery_unavailable'
    clock = handler.context.readiness_clock
    deadline = min(tap.deadline, clock() + port._caps['max_seconds'])

    def remaining():
        handler._read_checkpoint()
        value = min(handler._remaining_read_time(), deadline - clock())
        if value <= 0:
            raise TimeoutError()
        return value

    frame = tap.last
    identity = action_id + '-lookup'
    try:
        remaining()
        handler.adapter.sanitize(frame)
        parts = android_evidence_artifacts(attempt_id=claim['attempt_id'], before=frame, after=None,
            action_id=identity, action_seq=index+1, owner_kind='ITEM', include_observation_text=False,
            failure='layout_shift')
        lookup = StepEvidenceCommitter(port._http, claim, namespace='lookup')
        if not handler._commit_replay_step(index+1, identity, (), parts, committer=lookup):
            return None
        artifact = handler._step_ack['artifact_ids'][0]
        start = clock()
        grant = port.reserve(reason='layout_shift', action_id=identity, max_calls=1, timeout=remaining())
        if not grant.eligible:
            handler.recovery_reason = 'episode_exhausted'
            return None
        deadline = min(deadline, start + grant.reserved_seconds)
        payload = {**port._scope, 'generation': claim['generation'], 'action_id': identity,
                   'episode_id': str(grant.episode_id), 'artifact_id': artifact,
                   'image_hash': parts[0]['declared_hash'], 'geometry': asdict(frame.geometry),
                   'captured_at': frame.captured_at}
        try:
            result = port._http.request_layout_proposal(payload=payload, timeout=remaining())
        except WorkerHttpError as exc:
            handler.healer_calls += int(exc.provider_dispatched is True and not exc.replayed)
            return None
        handler.healer_calls += int(result.get('provider_dispatched') is True and result.get('replayed') is False)
        remaining()
        if (set(result) != {'episode_id','provider_dispatched','replayed','bounds'}
                or result['episode_id'] != str(grant.episode_id) or result['replayed'] is not False
                or result['provider_dispatched'] is not True or not corroborates(result['bounds'], tap.step, moved)):
            handler.recovery_reason = 'target_not_proven'
            return None
        tap.deadline = deadline
        tap.action = moved
        handler.recovery_reason = 'same_target'
        return frame
    except Exception:
        # Any lost response or failed fence is terminal for this proposal. Never resend.
        return None
