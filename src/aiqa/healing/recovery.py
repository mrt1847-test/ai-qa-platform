"""One bounded redispatch after a locator failure. This does not change the original QA result."""
from __future__ import annotations

from dataclasses import dataclass

from aiqa.healing.targets import validate_healing_proposal

LOCATOR_FAILURES = frozenset({"target_not_found", "layout_shift"})


@dataclass(frozen=True, slots=True)
class RecoveryDecision:
    dispatch_once: bool
    healer_calls: int
    reason: str
    changes_original_result: bool = False


def plan_bounded_recovery(*, reason, product_violation, dispatch_sent, proposal, observation, checkpoint, reserved_calls, already_used):
    """Allow one native repeat only for a proven same-target locator or layout failure."""

    if product_violation or reason not in LOCATOR_FAILURES:
        return RecoveryDecision(False, 0, "not_a_locator_failure")
    if dispatch_sent or already_used:
        return RecoveryDecision(False, 0, "already_sent")
    if type(reserved_calls) is not int or not 1 <= reserved_calls <= 2:
        return RecoveryDecision(False, 0, "episode_exhausted")
    try:
        allowed = checkpoint() is True
    except Exception:
        allowed = False
    if not allowed:
        return RecoveryDecision(False, 0, "control_blocked")
    if proposal is None:
        return RecoveryDecision(False, 0, "proposal_missing")
    decision = validate_healing_proposal(proposal, observation)
    if not decision.accepted or not decision.same_target:
        return RecoveryDecision(False, 0, "target_not_proven")
    return RecoveryDecision(True, 1, "same_target")


def request_locator_recovery(*, client, policy, action_id, reason, observation, checkpoint,
                             job_seconds, lease_seconds, clock) -> RecoveryDecision:
    """Reserve before asking for a single proposal. A rejected proposal still counts."""
    from uuid import UUID
    from aiqa.healing.policy import reserve_window

    if client is None or policy is None or type(reason) is not str or reason not in LOCATOR_FAILURES:
        return RecoveryDecision(False, 0, "not_a_locator_failure")
    attempts = 0
    try:
        started = clock()
        window = reserve_window(policy, int(job_seconds), int(lease_seconds))
        if window is None or checkpoint() is not True:
            return RecoveryDecision(False, 0, "control_blocked")
        calls, seconds = window
        remaining = started + seconds - clock()
        if remaining <= 0:
            return RecoveryDecision(False, 0, "episode_exhausted")
        receipt = client.reserve(reason=reason, action_id=action_id, max_calls=calls, timeout=remaining)
        if (receipt.eligible is not True or receipt.replayed is not False
                or type(receipt.reserved_calls) is not int or not 1 <= receipt.reserved_calls <= calls
                or type(receipt.reserved_seconds) is not int or not 1 <= receipt.reserved_seconds <= seconds):
            return RecoveryDecision(False, 0, "episode_exhausted")
        episode = UUID(str(receipt.episode_id))
        deadline = started + receipt.reserved_seconds
        if checkpoint() is not True or clock() >= deadline:
            return RecoveryDecision(False, 0, "control_blocked")
        attempts = 1
        proposal = client.proposal(reason=reason, action_id=action_id, observation=observation,
                                   episode_id=episode, timeout=deadline - clock())
        decision = plan_bounded_recovery(
            reason=reason, product_violation=False, dispatch_sent=False, proposal=proposal,
            observation=observation, checkpoint=lambda: checkpoint() is True and clock() < deadline,
            reserved_calls=receipt.reserved_calls, already_used=False,
        )
        if clock() >= deadline:
            return RecoveryDecision(False, attempts, "episode_exhausted")
        return RecoveryDecision(decision.dispatch_once, attempts, decision.reason, decision.changes_original_result)
    except Exception:
        return RecoveryDecision(False, attempts, "recovery_unavailable")
