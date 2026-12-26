"""Execute a sealed Android claim, keeping dispatch and evidence recovery separate."""
from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Any
from uuid import UUID

from aiqa.adapters.mobile_agent_android import MobileAgentAndroidAdapter, MobileAgentRejected
from aiqa.contracts.actions import Observation
from aiqa.models.broker import ModelBroker
from aiqa.replay.android_runner import AndroidDeterministicDriver, require_approved_digest
from aiqa.worker.android_evidence import StepEvidenceCommit, android_evidence_artifacts, android_evidence_events
from aiqa.worker.android_prepare import AppPreparationFailed
from aiqa.worker.case_context import CaseContextRejected, WorkerCaseContext, resolve_claim_case_context
from aiqa.worker.check_binding_pin import WorkerCheckBindingPin, resolve_claim_check_binding_pin
from aiqa.worker.control import RemoteLeaseGuard
from aiqa.worker.dispatch_journal import DispatchJournal, JournalWriteError
from aiqa.worker.healing_pin import WorkerHealingPin, resolve_claim_healing_pin
from aiqa.worker.native_source import NativeSource, resolve_claim_native_source
from aiqa.worker.replay_check_coverage import RequiredCheckCoverage, validate_coverage_source, validate_observed_at
from aiqa.worker.replay_limits import ReplayLimits, resolve_replay_limits
from aiqa.worker.runner import ACTION_LIMIT, MonotonicInstant
from aiqa.worker.runtime import HandlerResult
from aiqa.worker.spool import EvidenceSpool

_REPLAY_PURPOSES = frozenset({"trial", "regression"})


@dataclass(frozen=True, slots=True)
class ClaimReplayPin:
    """Package digest/plan/healing taken from the server claim, not worker env."""

    package_id: str | None
    package_hash: str | None
    approved_plan: str | None
    healing_enabled: bool | None


def resolve_claim_replay_pin(snapshot: dict[str, Any]) -> ClaimReplayPin:
    """Prefer claim-fixed package references over global worker environment pins."""

    package_id = snapshot.get("replay_package_id")
    package_hash = snapshot.get("replay_package_hash")
    plan = snapshot.get("approved_plan")
    healing = snapshot.get("self_healing_enabled")
    return ClaimReplayPin(
        None if type(package_id) is not str or package_id.strip() == "" else package_id,
        None if type(package_hash) is not str or package_hash.strip() == "" else package_hash,
        None if type(plan) is not str or plan.strip() == "" else plan,
        None if type(healing) is not bool else healing,
    )


@dataclass
class AndroidReplayContext:
    """Approved immutable plan inputs for trial/regression. Actor authoring stays 0."""

    expected_serial: str
    approved_digest: str
    approved_plan: str
    before: Observation | None = None
    after: Observation | None = None
    lease_remaining_seconds: float = 60.0
    mono_seconds: float | None = 100.0
    cancelled: bool | Callable[[], bool] = False
    healing_enabled: bool = False
    heal_budget_remaining: int = 0
    checks: tuple[object, ...] = ()
    verify_broker: object | None = None
    verify_transport: object | None = None
    verify_control: object | None = None
    healable_check_id: str | None = None
    approved_failure_reason: str | None = None
    healing_context: object | None = None
    step_observations: tuple[tuple[Observation, Observation], ...] = ()
    live_capture: Callable[[], Observation] | None = None
    hierarchy_observer: Callable[..., object] | None = None
    hierarchy_capture: Callable[..., object] | None = None
    max_seconds: float | None = None
    max_actions: int = 50
    remote_checkpoint: Callable[[str], object] | None = None

    prepare_device: Callable[[], None] | None = None
    target_preparer: object | None = None
    require_case_context: bool = False
    step_evidence_commit: StepEvidenceCommit | None = None
    verification_client: object | None = None
    readiness_enabled: bool = False
    readiness_timeout: float = 30.0
    readiness_clock: Callable[[],float] = time.monotonic
    readiness_pause: Callable[[float],None] = time.sleep
    healing_client: object | None = None
    episode_transport: object | None = None
    row_session_factory: Callable | None = None


@dataclass
class AndroidReplayHandler:
    """Replay each sealed plan line: observe → dispatch → observe → Check. Actor AI 0."""

    adapter: MobileAgentAndroidAdapter
    driver: AndroidDeterministicDriver
    broker: ModelBroker
    guard: RemoteLeaseGuard
    journal: DispatchJournal
    spool: EvidenceSpool
    context: AndroidReplayContext
    dispatch_count: int = 0
    authoring_calls_seen: int = 0
    healer_calls: int = 0
    verifier_calls: int = 0
    recovery_reason: str = ""
    original_failure: str = ""
    package_digest_after: str = ""
    stopped_reason: str = ""
    _limits: ReplayLimits | None = field(default=None, init=False, repr=False)
    _mono_origin: float | None = field(default=None, init=False, repr=False)
    _healing_pin: WorkerHealingPin | None = field(default=None, init=False, repr=False)

    _device_prepared: bool = field(default=False, init=False, repr=False)
    _case_context: WorkerCaseContext | None = field(default=None, init=False, repr=False)

    _prepared_frame: Observation | None = field(default=None, init=False, repr=False)
    preparation_artifact_ids: tuple[str, ...] = field(default=(), init=False)

    check_coverage: tuple[RequiredCheckCoverage, ...] = field(default=(), init=False)
    _native_source: NativeSource | None = field(default=None,init=False,repr=False)
    _check_binding_pin: WorkerCheckBindingPin | None = field(default=None,init=False,repr=False)

    def handle(self, claim: dict[str, Any]) -> HandlerResult:
        self.recovery_reason = ''
        self._episode = None
        self._active_claim=claim;self._normalized_checks=[];self._step_ack=None;self._step_artifact_ids=[]
        self._pending_step_recovery=None;self._capture_incomplete=False
        self._current_action_id='';self._current_after_artifact=None
        from contextlib import ExitStack
        from aiqa.worker.android_rows import AvdRowSessions, RowResetFailed
        result = None
        try:
            self.original_failure = ''
            self.healer_calls = self.verifier_calls = self.authoring_calls_seen = 0
            with ExitStack() as sessions:
                rows = self.context.row_session_factory
                if isinstance(rows, AvdRowSessions) and rows.blocked:
                    self.dispatch_count = 0
                    raise RowResetFailed()
                result = self._handle(claim, sessions)
                if result.outcome == "completed" and claim["snapshot"].get("limits", {}).get("build_id"):
                    try:
                        self._replay_gate(claim, phase="before_lookup", read_only=True)
                        if self.context.target_preparer is None or self._case_context is None:
                            raise AppPreparationFailed("build_unverified")
                        self.context.target_preparer.verify_build(claim, self._case_context.target.android_package)
                    except (AppPreparationFailed, _ReplayCaptureFailed) as exc:
                        self.stopped_reason = getattr(exc, "reason", "build_unverified")
                        result = replace(result, outcome="error", evidence_complete=False)
        except RowResetFailed:
            self.stopped_reason = 'row_reset_failed'
            if result is None:
                result = _fail_closed(self.stopped_reason, evidence_complete=False)
            result = replace(result, outcome='error', cleanup_failed=True)
        finally:
            if self._case_context and 'row_inputs' in self._case_context.to_document():
                self._case_context = None
            self._active_claim = self._episode = None
        from aiqa.contracts.diagnostics import diagnostics
        changes={'check_results':tuple(self._normalized_checks), 'diagnostics':diagnostics(self)}
        if self._capture_incomplete:changes['evidence_complete']=False
        if self._pending_step_recovery is not None:
            changes.update(evidence_recovery=self._pending_step_recovery,evidence_complete=False,
                evidence_events=(),evidence_artifacts=())
        if self._step_ack is not None:
            changes.update(evidence_events=(),evidence_artifacts=(),last_ack_seq=self._step_ack['contiguous_seq'],
                last_ack_hash=self._step_ack['prefix_hash'],final_seq=self._step_ack['contiguous_seq'],
                source_artifact_hashes=tuple(self._step_artifact_ids))
        return replace(result,**changes)

    def _handle(self, claim: dict[str, Any], sessions) -> HandlerResult:
        self.check_coverage = ()
        self._native_source = None
        self._check_binding_pin = None
        self._device_prepared = False
        self.dispatch_count = self.authoring_calls_seen = 0
        self.healer_calls = self.verifier_calls = 0
        self._recovery_attempted = False
        self.original_failure = self.package_digest_after = self.stopped_reason = ""
        self._limits = self._healing_pin = self._mono_origin = None
        self._prepared_frame = None
        self.preparation_artifact_ids = ()
        self._case_context = None
        try:
            self._case_context = resolve_claim_case_context(claim, required=self.context.require_case_context)
            if self.context.require_case_context and self._case_context is not None and self._case_context.target.kind != "android":
                raise CaseContextRejected("Android target is required")
        except CaseContextRejected:
            self.stopped_reason = "case_context_invalid"
            return _fail_closed(self.stopped_reason, evidence_complete=False)
        snapshot = claim.get("snapshot")
        if type(snapshot) is not dict:
            return _fail_closed("snapshot_missing")
        purpose = str(snapshot.get("purpose", ""))
        if purpose not in _REPLAY_PURPOSES:
            return _fail_closed("wrong_purpose")
        if self._is_cancelled() or snapshot.get("cancel_requested") is True:
            return _fail_closed("cancelled", evidence_complete=False)

        serial = str(snapshot.get("serial") or snapshot.get("native_id") or "")
        if serial == "" or serial != self.context.expected_serial:
            return _fail_closed("serial_mismatch")

        if isinstance(snapshot.get("limits"), dict) and snapshot["limits"].get("build_id"):
            if self.context.target_preparer is None or self._case_context is None:
                self.stopped_reason = "build_unverified"
                return _fail_closed(self.stopped_reason, evidence_complete=False)
        try:
            self._limits = resolve_replay_limits(snapshot,
                worker_actions=self.context.max_actions, worker_seconds=self.context.max_seconds)
            self._healing_pin = resolve_claim_healing_pin(snapshot)
        except ValueError:
            self.stopped_reason = "replay_pin_invalid"
            return _fail_closed(self.stopped_reason, evidence_complete=False)
        if self._healing_pin.enabled and self.context.healing_client is None:
            from aiqa.worker.healing_episode import ClaimedEpisode
            port = self.context.episode_transport
            try:
                if (not self.context.step_evidence_commit or not all(callable(getattr(port, name, None))
                        for name in ('commit_evidence', 'reserve_healing_episode', 'request_layout_proposal'))):
                    raise ValueError()
                self._episode = ClaimedEpisode(port, claim)
            except (ValueError, TypeError, KeyError, AttributeError):
                self.stopped_reason = "healing_runtime_unavailable"
                return _fail_closed(self.stopped_reason, evidence_complete=False)
        try:
            self._native_source=resolve_claim_native_source(claim,case_context=self._case_context)
        except ValueError:
            self.stopped_reason='native_source_invalid'
            return _fail_closed('native_source_invalid',evidence_complete=False)

        try:
            self._check_binding_pin=resolve_claim_check_binding_pin(claim,case_context=self._case_context,native_source=self._native_source)
        except ValueError:
            self.stopped_reason='check_bindings_invalid'
            return _fail_closed(self.stopped_reason,evidence_complete=False)

        pin = resolve_claim_replay_pin(snapshot)
        approved_digest = pin.package_hash or self.context.approved_digest
        approved_plan = pin.approved_plan or self.context.approved_plan
        healing_enabled = pin.healing_enabled
        if healing_enabled is None:
            healing_enabled = self.context.healing_enabled
        if purpose == "trial":
            healing_enabled = False
        presented = pin.package_hash or str(snapshot.get("approved_digest") or snapshot.get("digest") or "")
        if pin.package_hash is not None and snapshot.get("approved_digest") not in {None, ""}:
            if str(snapshot.get("approved_digest")) != pin.package_hash:
                return _fail_closed("digest_changed", evidence_complete=False)
        try:
            require_approved_digest(presented, approved_digest)
        except Exception:
            return _fail_closed("digest_changed", evidence_complete=False)

        attempt_id = str(claim.get("attempt_id") or "")
        if attempt_id == "":
            return _fail_closed("attempt_missing")
        try:
            self.driver.bind_attempt(UUID(attempt_id))
        except (TypeError, ValueError):
            return _fail_closed("attempt_missing")

        self.guard.begin_attempt(attempt_id)
        self._mono_now()
        plan_lines = _replay_plan_lines(approved_plan)
        if not plan_lines:
            return _fail_closed("plan_missing", evidence_complete=False)
        from aiqa.domain.row_inputs import android_inputs
        try:
            inputs = self._case_context.to_document().get('row_inputs', ()) if self._case_context else ()
            bound_text = android_inputs(plan_lines, self._native_source, inputs)
        except ValueError:
            self.stopped_reason = 'dataset_input_mismatch'
            return _fail_closed(self.stopped_reason, evidence_complete=False)
        if self.context.target_preparer is not None and len(plan_lines) >= ACTION_LIMIT:
            self.stopped_reason = "action_budget"
            return _fail_closed("action_budget", evidence_complete=False)

        if self.context.require_case_context:
            try:
                validate_coverage_source(self._case_context)
            except ValueError:
                self.stopped_reason = "check_coverage_limits"
                return _fail_closed("check_coverage_limits", evidence_complete=False)

        self.dispatch_count = 0
        self.authoring_calls_seen = 0
        self.healer_calls = 0
        self._recovery_attempted = False
        self.verifier_calls = 0
        self.original_failure = ""
        self.package_digest_after = approved_digest
        self.stopped_reason = ""
        before_authoring = self.broker.authoring_calls
        all_events: list[dict[str, Any]] = []
        all_artifacts: list[dict[str, Any]] = []
        previous_after: Observation | None = None
        base_action_id = str(snapshot.get("action_id") or f"replay-{attempt_id}")

        for step_index, plan_line in enumerate(plan_lines):
            moved_before_send = False
            self._tap_guard = None
            self._step_deadline = None
            try:
                self._replay_gate(claim, phase="before_lookup")
                from aiqa.worker.case_context import has_dataset
                if step_index == 0 and has_dataset(snapshot) and (self.context.live_capture
                        or self.context.target_preparer or self.context.row_session_factory):
                    factory = self.context.row_session_factory
                    from aiqa.worker.android_rows import AvdRowSessions
                    if factory is None:
                        raise _ReplayCaptureFailed("row_isolation_unavailable")
                    if isinstance(factory, AvdRowSessions):
                        session = factory(attempt_id, fence=lambda: self._replay_gate(
                            claim, phase='before_lookup', read_only=True))
                    else:
                        session = factory(attempt_id)
                    if sessions.enter_context(session) is not True:
                        raise _ReplayCaptureFailed("row_isolation_unavailable")
            except _ReplayCaptureFailed as exc:
                self.stopped_reason = exc.reason
                if self.dispatch_count == 0:
                    return _fail_closed(exc.reason, evidence_complete=False)
                break

            action_id = (
                base_action_id if len(plan_lines) == 1 else f"{base_action_id}-{step_index + 1}"
            )
            self._current_action_id=action_id;self._current_after_artifact=None
            if self.journal.is_ambiguous(attempt_id, action_id):
                if self.dispatch_count == 0:
                    return HandlerResult(
                        actions=0,
                        outcome="error",
                        evidence_complete=False,
                        ambiguous_dispatch=True,
                    )
                self.stopped_reason = "ambiguous_dispatch"
                break

            try:
                if self.context.target_preparer is not None and not self._device_prepared:
                    try:
                        prepared = self.context.target_preparer.prepare(claim,self._case_context,
                            checkpoint=lambda:self._replay_gate(claim,phase="before_lookup"))
                    except AppPreparationFailed as exc:
                        raise _ReplayCaptureFailed(exc.reason,ambiguous=exc.ambiguous) from exc
                    self._device_prepared = True
                    self._prepared_frame = prepared.observation
                    self.preparation_artifact_ids = prepared.artifact_ids
                if self.context.prepare_device is not None and not self._device_prepared:
                    self._replay_gate(claim,phase="before_lookup")
                    try:
                        self.context.prepare_device()
                    except Exception as exc:
                        raise _ReplayCaptureFailed("device_prepare_failed") from exc
                    self._device_prepared = True
                before, after = self._observations_for_step(step_index, previous_after)
                if self._native_source and self._tap_guard is None and self._case_context:
                    from aiqa.worker.android_bound_dispatch import guard_fixed_action
                    try:
                        before = guard_fixed_action(self._native_source.steps[step_index], before,
                            self.context.live_capture, self._case_context.target.android_package,
                            self._read_checkpoint, self._remaining_read_time())
                        self._read_checkpoint()
                    except (ValueError, OSError, TimeoutError) as exc:
                        from aiqa.replay.targets import TargetMismatch
                        failure = _ReplayCaptureFailed(str(exc) if isinstance(exc, TargetMismatch)
                                                       else 'target_observation_failed')
                        failure.frame = getattr(exc, 'last_observation', before)
                        raise failure from exc
            except _ReplayCaptureFailed as exc:
                self.original_failure = exc.reason
                self.stopped_reason = "ambiguous_dispatch" if exc.ambiguous else exc.reason
                frame = getattr(exc, "frame", None)
                if frame is not None:
                    self._partial_step(frame, step_index+1, exc.reason, all_artifacts)
                if self.dispatch_count == 0:
                    return replace(_fail_closed(exc.reason, evidence_complete=False, ambiguous=exc.ambiguous),
                                   evidence_artifacts=tuple(all_artifacts))
                break

            try:
                self.journal.append(attempt_id, action_id, "planned")
            except JournalWriteError:
                if self.dispatch_count == 0:
                    return _fail_closed("journal_blocked", evidence_complete=False)
                self.stopped_reason = "journal_blocked"
                break

            try:
                replay_before=before
                replay_after=after if after is not None else before
                replay_line=plan_line
                if self._native_source is not None:
                    from aiqa.replay.android_native_trace import mobile_action
                    from aiqa.adapters.mobile_agent_android import _physical_identity
                    self.adapter.sanitize(before)
                    self.adapter.sanitize(replay_after)
                    step=self._native_source.steps[step_index]
                    geo=before.geometry
                    if geo is None or (geo.physical_width,geo.physical_height,geo.rotation)!=(step.width,step.height,step.rotation):
                        raise MobileAgentRejected('native source geometry changed')
                    replay_line=mobile_action(self._tap_guard.action if self._tap_guard else step.action)
                    replay_before=_physical_identity(before)
                    replay_after=_physical_identity(replay_after)
                replay_line = bound_text.get(step_index, replay_line)
                def send():
                    return self.adapter.replay_step(
                        plan_response=replay_line,
                        observation=replay_before,
                        after=replay_after,
                        driver=self.driver,
                        broker=self.broker,
                        before_native_send=lambda: self._before_native_replay_send(claim, action_id),
                    )
                try:
                    recorded = send()
                except _ReplayCaptureFailed as exc:
                    from aiqa.worker.android_bound_dispatch import LayoutShift
                    from aiqa.worker.healing_episode import recover_layout
                    if not isinstance(exc.__cause__, LayoutShift) or self._episode is None:
                        raise
                    moved = exc.__cause__.action
                    recovered = recover_layout(self, claim, step_index, action_id, moved)
                    if recovered is None:
                        if self._pending_step_recovery is not None:
                            raise _ReplayCaptureFailed("evidence_commit_failed") from exc
                        raise
                    before = recovered
                    replay_before = replay_after = _physical_identity(before)
                    replay_line = mobile_action(moved)
                    recorded = send()
                    moved_before_send = True
                except MobileAgentRejected as exc:
                    states = self.journal.states(action_id, attempt_id)
                    sent = "dispatch_started" in states or "unknown" in states
                    if self._tap_guard or sent or not self._accept_locator_recovery(action_id, str(exc.reason), replay_before):
                        raise
                    recorded = send()
                if recorded.dispatch.native_calls != 1:
                    raise _ReplayCaptureFailed("replay_blocked")
            except _ReplayCaptureFailed as exc:
                uncertain = exc.ambiguous or self.journal.is_ambiguous(attempt_id, action_id)
                self.stopped_reason = "ambiguous_dispatch" if uncertain else exc.reason
                if self._pending_step_recovery is None and self._tap_guard is not None and self._tap_guard.last is not None:
                    self._partial_step(self._tap_guard.last, step_index+1, self.stopped_reason, all_artifacts)
                if self.dispatch_count == 0:
                    return replace(_fail_closed(self.stopped_reason, evidence_complete=False, ambiguous=uncertain),
                                   evidence_artifacts=tuple(all_artifacts))
                break
            except MobileAgentRejected as exc:
                uncertain = self.journal.mark_started_only_unknown(attempt_id, action_id) == "unknown"
                self.original_failure = str(exc.reason)
                self.stopped_reason = "ambiguous_dispatch" if uncertain else "replay_rejected"
                self._partial_step(before, step_index+1, self.stopped_reason, all_artifacts)
                if self.dispatch_count == 0:
                    return replace(_fail_closed("replay_rejected", evidence_complete=False, ambiguous=uncertain),
                                   evidence_artifacts=tuple(all_artifacts))
                break

            if after is None:
                try:
                    live = self.context.live_capture
                    after = self._capture_after_step(step_index) if live is not None else None
                    if after is None or not after.capture_ok or after.png == b"":
                        raise _ReplayCaptureFailed("after_evidence_missing")
                    if self.context.require_case_context:
                        validate_observed_at(after.captured_at)
                except TimeoutError as exc:
                    # The driver acknowledged the input; a loading timeout is a read failure,
                    # not permission to send the same input again.
                    after=getattr(exc,'last_observation',None)
                    self.stopped_reason='loading_timeout'
                    if after is None:
                        self.dispatch_count+=1
                        self.journal.append(attempt_id,action_id,'acknowledged')
                        self._partial_step(before, step_index+1, "after_loading_timeout", all_artifacts)
                        break
                except Exception as exc:
                    if isinstance(exc,_ReplayCaptureFailed) and exc.reason!='after_evidence_missing':
                        # The command already returned its ACK. Cancelling a read must
                        # retain that fact and must never authorize another dispatch.
                        self.dispatch_count+=1
                        self.journal.append(attempt_id,action_id,'acknowledged')
                        self.stopped_reason=exc.reason;self._capture_incomplete=True
                        if exc.reason == 'loading_timeout':
                            self._partial_step(before, step_index+1, 'after_loading_timeout', all_artifacts)
                        break
                    self.journal.mark_started_only_unknown(attempt_id, action_id)
                    self.original_failure = "after_evidence_missing"
                    self.stopped_reason = "ambiguous_dispatch"
                    self._partial_step(before, step_index+1, "after_evidence_missing", all_artifacts)
                    if self.dispatch_count == 0:
                        return replace(_fail_closed("after_evidence_missing", evidence_complete=False, ambiguous=True),
                                       evidence_artifacts=tuple(all_artifacts))
                    break

            self.dispatch_count += 1
            step_authoring = self.broker.authoring_calls - before_authoring
            self.authoring_calls_seen = step_authoring
            if step_authoring != 0 or recorded.authoring_calls != 0:
                return _fail_closed("actor_ai_forbidden", evidence_complete=False)

            try:
                self.journal.append(attempt_id, action_id, "acknowledged")
                self.journal.append(attempt_id, action_id, "observed")
            except JournalWriteError:
                if self.dispatch_count == 1:
                    return _fail_closed("journal_observe_failed", evidence_complete=False, ambiguous=True)
                self.stopped_reason = "journal_observe_failed"
                self.dispatch_count -= 1
                break

            self._prepared_observation = None
            if self._native_source and step.scroll and not self.stopped_reason:
                from aiqa.replay.readiness import swipe_progress
                try:
                    if not swipe_progress(before, after, step.action):
                        self.stopped_reason = 'scroll_no_progress'
                except (ValueError, OSError):
                    self.stopped_reason = 'scroll_frame_invalid'
            save_after = self._native_source is None or bool(self.stopped_reason)
            if self.context.require_case_context and not self.stopped_reason:
                from aiqa.worker.bound_check_evaluation import prepare_bound_observation, scheduled_checks
                try:
                    save_after = bool(scheduled_checks(self._case_context, self._check_binding_pin, self._native_source,
                        action_index=step_index+1, total_actions=len(plan_lines)))
                    prepared = prepare_bound_observation(self._case_context, self._check_binding_pin, self._native_source,
                        action_index=step_index+1, total_actions=len(plan_lines), observed_at=after.captured_at,
                        hierarchy_observer=self.context.hierarchy_capture or self.context.hierarchy_observer,
                        checkpoint=self._read_checkpoint,
                        timeout=self._remaining_read_time(), clock=self.context.readiness_clock,
                        pause=self.context.readiness_pause)
                    frame = prepared[3]
                    if frame is not None:
                        if frame.geometry != after.geometry:
                            raise ValueError("check geometry changed")
                        validate_observed_at(frame.captured_at)
                        self.adapter.sanitize(frame)
                        after = frame
                    self._prepared_observation = prepared
                except _ReplayCaptureFailed as exc:
                    self.stopped_reason=exc.reason
                    self._capture_incomplete=True
                    break
                except (ValueError, MobileAgentRejected):
                    self._prepared_observation = ({}, "hierarchy_unavailable", after.captured_at, None)
            save_after = save_after or moved_before_send
            coverage_start = len(self.check_coverage)
            if self.context.step_evidence_commit is not None or self.stopped_reason:
                # Upload current evidence before a server verifier may use its image.
                packet_events=android_evidence_events(attempt_id=attempt_id,before=before,after=after,
                    action_id=action_id,seq_base=len(all_events),action_seq=step_index+1)
                packet_artifacts=android_evidence_artifacts(attempt_id=attempt_id,before=before,after=after,
                    action_id=action_id,action_seq=step_index+1,owner_kind='ITEM',include_observation_text=False,
                    failure=self.stopped_reason, save_after=save_after)
                if self.context.step_evidence_commit is None:
                    all_events.extend(packet_events)
                    all_artifacts.extend(packet_artifacts)
                elif not self._commit_replay_step(step_index+1, action_id, packet_events, packet_artifacts):
                    break
            if self.stopped_reason:break
            try:
                verify = self._verify_and_heal(
                    after,
                    healing_enabled=healing_enabled,
                    approved_digest=approved_digest,
                    action_index=step_index + 1, total_actions=len(plan_lines),
                )
            except _ReplayCaptureFailed as exc:
                self.stopped_reason=exc.reason
                break
            self.package_digest_after = verify.record.package_digest_after
            self.healer_calls += int(verify.record.healer_calls)
            self.verifier_calls += int(verify.record.verifier_calls)
            if verify.record.original_failure:
                self.original_failure = verify.record.original_failure
            events = android_evidence_events(
                attempt_id=attempt_id,
                before=before,
                after=after,
                action_id=action_id,
                seq_base=len(all_events),
                action_seq=step_index + 1,
            )
            all_events.extend(events)
            all_artifacts.extend(
                android_evidence_artifacts(
                    attempt_id=attempt_id,
                    action_id=action_id,
                    before=before,
                    after=after,
                    action_seq=step_index + 1,
                    owner_kind="ITEM",
                    check_coverage=self.check_coverage[coverage_start:],
                    save_after=save_after,
                    include_observation_text=not self.context.require_case_context,
                )
            )
            for row in self.check_coverage[coverage_start:]:
                self._normalized_checks.append({**asdict(row),'action_id':action_id})
            previous_after = after
            if not verify.success:
                self.stopped_reason = "check_failed"
                hashes = tuple(str(event["payload_hash"]) for event in all_events)
                return HandlerResult(
                    actions=self.dispatch_count,
                    outcome="error",
                    evidence_complete=True,
                    ambiguous_dispatch=False,
                    final_seq=len(all_events),
                    last_ack_seq=0,
                    last_ack_hash="",
                    evidence_events=tuple(all_events),
                    evidence_artifacts=tuple(all_artifacts),
                    source_artifact_hashes=hashes,
                )

        if self.dispatch_count < 1:
            if self.stopped_reason:
                return _fail_closed(self.stopped_reason, evidence_complete=False)
            return _fail_closed("replay_rejected", evidence_complete=False)

        hashes = tuple(str(event["payload_hash"]) for event in all_events)
        if self._case_context and 'check_expression' in self._case_context.to_document():
            from aiqa.domain.check_expressions import coverage_verdict
            if coverage_verdict(self._case_context, self.check_coverage, self._check_binding_pin) != 'PASS':
                self.stopped_reason = self.stopped_reason or 'check_failed'
        elif self.context.require_case_context and any(row.result.status!='satisfied' for row in self.check_coverage):
            self.stopped_reason = self.stopped_reason or 'check_failed'
        if self.stopped_reason == "cancelled":
            return HandlerResult(
                actions=self.dispatch_count,
                outcome="cancelled",
                evidence_complete=True,
                ambiguous_dispatch=False,
                final_seq=len(all_events),
                last_ack_seq=0,
                last_ack_hash="",
                evidence_events=tuple(all_events),
                evidence_artifacts=tuple(all_artifacts),
                source_artifact_hashes=hashes,
            )
        if self.stopped_reason:
            return HandlerResult(
                actions=self.dispatch_count,
                outcome="error",
                evidence_complete=True,
                ambiguous_dispatch=self.stopped_reason == "ambiguous_dispatch",
                final_seq=len(all_events),
                last_ack_seq=0,
                last_ack_hash="",
                evidence_events=tuple(all_events),
                evidence_artifacts=tuple(all_artifacts),
                source_artifact_hashes=hashes,
            )
        return HandlerResult(
            actions=self.dispatch_count,
            outcome="completed",
            evidence_complete=True,
            ambiguous_dispatch=False,
            final_seq=len(all_events),
            last_ack_seq=0,
            last_ack_hash="",
            evidence_events=tuple(all_events),
            evidence_artifacts=tuple(all_artifacts),
            source_artifact_hashes=hashes,
        )

    def _mono_now(self) -> MonotonicInstant:
        value = time.monotonic() if self.context.mono_seconds is None else float(self.context.mono_seconds)
        if self._limits is not None or self.context.mono_seconds is None:
            if self._mono_origin is None:
                self._mono_origin = value
            value = max(0.0, value - self._mono_origin)
        return MonotonicInstant(value)

    def _replay_gate(self, claim, *, phase, read_only=False):
        if self._is_cancelled() or claim["snapshot"].get("cancel_requested") is True:
            raise _ReplayCaptureFailed("cancelled")
        remote = self.context.remote_checkpoint
        requires_remote = phase == "before_dispatch" or (self.context.require_case_context and phase == "before_lookup")
        if self.context.require_case_context and requires_remote and remote is None:
            raise _ReplayCaptureFailed("remote_checkpoint_missing")
        if remote is not None and requires_remote:
            decision = remote(phase)
            if getattr(decision, "allowed", None) is not True:
                raise _ReplayCaptureFailed("remote_checkpoint_blocked")
            if self._is_cancelled():
                raise _ReplayCaptureFailed("cancelled")
            self.guard.note_heartbeat(self._mono_now())
        now = self._mono_now()
        seconds = self._limits.timeout_seconds if self._limits is not None else self.context.max_seconds
        if seconds is not None and now.seconds >= seconds:
            raise _ReplayCaptureFailed("time_budget")
        ceiling = self._limits.max_actions if self._limits is not None else self.context.max_actions
        if not read_only and self.dispatch_count >= ceiling:
            raise _ReplayCaptureFailed("action_budget")
        # Preserve the legacy fake-clock seam; live claims use a real current fence.
        self.guard.note_heartbeat(now)
        decision = self.guard.authorize(now, self.context.lease_remaining_seconds, phase=phase)
        if not decision.allowed:
            raise _ReplayCaptureFailed(str(decision.reason or "lease_expired"))

    def _before_native_replay_send(self, claim, action_id):
        self._replay_gate(claim, phase="before_lookup")
        if self._tap_guard is not None:
            try:
                self._tap_guard.confirm()
            except (ValueError, OSError, TimeoutError) as exc:
                raise self._tap_failure(exc) from exc
        attempt_id = str(claim["attempt_id"])
        try:
            self.journal.append(attempt_id, action_id, "dispatch_started")
            try:
                self._replay_gate(claim, phase="before_dispatch")
                if ((self._tap_guard and self.context.readiness_clock() >= self._tap_guard.deadline)
                        or self._step_deadline is not None and self.context.readiness_clock() >= self._step_deadline):
                    raise _ReplayCaptureFailed('loading_timeout')
            except _ReplayCaptureFailed:
                self.journal.append(attempt_id, action_id, "not_sent")
                raise
        except JournalWriteError as exc:
            raise _ReplayCaptureFailed("journal_blocked") from exc

    def _is_cancelled(self) -> bool:
        flag = self.context.cancelled
        if callable(flag):
            return bool(flag())
        return bool(flag)

    def _accept_locator_recovery(self, action_id, reason, observation) -> bool:
        from aiqa.healing.recovery import LOCATOR_FAILURES, request_locator_recovery

        pin = self._healing_pin
        if (self.context.healing_client is None or pin is None or not pin.enabled or self._active_claim is None
                or self._active_claim["snapshot"].get("purpose") != "regression"
                or reason not in LOCATOR_FAILURES or self._recovery_attempted
                or self._limits is not None and self.verifier_calls >= self._limits.max_model_calls):
            return False
        self._recovery_attempted = True
        try:
            remaining = self._remaining_read_time()
        except _ReplayCaptureFailed:
            return False
        decision = request_locator_recovery(
            client=self.context.healing_client, policy=pin.policy, action_id=action_id,
            reason=reason, observation=observation, checkpoint=self._read_checkpoint,
            job_seconds=remaining, lease_seconds=self.context.lease_remaining_seconds,
            clock=self.context.readiness_clock,
        )
        self.healer_calls += decision.healer_calls
        self.recovery_reason = decision.reason
        self.original_failure = reason
        if not decision.dispatch_once or decision.changes_original_result:
            return False
        return True

    def _read_checkpoint(self):
        if self._is_cancelled():raise _ReplayCaptureFailed('cancelled')
        claim=getattr(self,'_active_claim',None)
        if claim is not None:self._replay_gate(claim,phase='before_lookup',read_only=True)
        return True

    def _partial_step(self, frame, seq, failure, artifacts):
        """Keep an honest before-only diagnostic. No observed event or synthetic after."""
        self._capture_incomplete = True
        try:
            self.adapter.sanitize(frame)
        except (ValueError, MobileAgentRejected):
            return
        parts = android_evidence_artifacts(attempt_id=self._active_claim["attempt_id"], before=frame,
            after=None, action_id=self._current_action_id, action_seq=seq, owner_kind="ITEM",
            include_observation_text=False, failure=failure)
        if self.context.step_evidence_commit:
            self._commit_replay_step(seq, self._current_action_id, (), parts)
        else:
            artifacts.extend(parts)

    def _commit_replay_step(self, seq, identity, events, artifacts, *, committer=None):
        commit = committer if committer is not None else self.context.step_evidence_commit
        def send():
            return commit(action_seq=seq, action_id=identity, events=list(events), artifacts=list(artifacts))
        try:
            ack = send()
            self._step_ack = ack
            self._step_artifact_ids.extend(ack["artifact_ids"])
            for part, artifact_id in zip(artifacts, ack["artifact_ids"], strict=True):
                if part["role"] == "after":
                    self._current_after_artifact = artifact_id
            return True
        except Exception:
            self.stopped_reason = "evidence_commit_failed"
            confirm = getattr(commit, "confirm_turn", None)
            self._pending_step_recovery = (lambda: confirm(seq)) if callable(confirm) else send
            return False

    def _remaining_read_time(self):
        limit=self._limits.timeout_seconds if self._limits else self.context.max_seconds
        remaining=30.0 if limit is None else limit-self._mono_now().seconds
        if remaining<=0:raise _ReplayCaptureFailed('time_budget')
        wait = self._limits.element_wait_seconds if self._limits else 30
        from aiqa.worker.replay_limits import remaining_step_wait
        deadline = getattr(self, '_step_deadline', None)
        budget = remaining_step_wait(worker=self.context.readiness_timeout, approved=wait,
            job=remaining, lease=self.context.lease_remaining_seconds, margin=self.guard.action_margin_seconds,
            step=None if deadline is None else deadline-self.context.readiness_clock())
        if not budget:
            raise _ReplayCaptureFailed('loading_timeout')
        return budget

    def _bounded_capture(self, live, timeout):
        from aiqa.worker.android_jobs import AndroidLiveCapture
        if not isinstance(live, AndroidLiveCapture):
            return live
        deadline = time.monotonic() + timeout
        def capture():
            result = live.observer.observe(capture=True, deadline=deadline)
            if result.observation is None or not result.observation.capture_ok:
                if time.monotonic() >= deadline or result.reason == 'observation_timeout':
                    from aiqa.replay.readiness import ReadinessTimeout
                    raise ReadinessTimeout()
                raise _ReplayCaptureFailed(result.reason or "capture_failed")
            return result.observation
        return capture

    def _capture_after_step(self,index):
        live=self.context.live_capture
        if not self.context.readiness_enabled or self._native_source is None:return live()
        from aiqa.replay.readiness import wait_for_settled
        delay=self._native_source.steps[index].post_wait_seconds if self._native_source else 0
        deadline=self.context.readiness_clock()+delay
        for _ in range(121):
            if self.context.readiness_clock() >= deadline:
                break
            self._read_checkpoint()
            self.context.readiness_pause(min(.25, self._remaining_read_time(),
                max(0,deadline-self.context.readiness_clock())))
        else:
            raise _ReplayCaptureFailed('loading_timeout')
        timeout = self._remaining_read_time()
        return wait_for_settled(self._bounded_capture(live, timeout),self._read_checkpoint,timeout=timeout,
            clock=self.context.readiness_clock,pause=self.context.readiness_pause)

    def _tap_failure(self, exc):
        from aiqa.replay.targets import TargetMismatch
        reason = str(exc) if isinstance(exc, TargetMismatch) else (
            'loading_timeout' if isinstance(exc, TimeoutError) else 'target_observation_failed')
        failure = _ReplayCaptureFailed(reason)
        failure.frame = self._tap_guard.last
        return failure

    def _observations_for_step(
        self, step_index: int, previous_after: Observation | None
    ) -> tuple[Observation, Observation | None]:
        """Resolve before/after for one sealed plan line. Live after is captured post-dispatch."""

        def checked(before,after):
            if self.context.require_case_context:
                try:
                    validate_observed_at(before.captured_at)
                    if after is not None:validate_observed_at(after.captured_at)
                except ValueError as exc:
                    raise _ReplayCaptureFailed("capture_time_invalid") from exc
            return before,after

        step = self._native_source.steps[step_index] if self._native_source else None
        if step is not None and step.wait_limit_seconds is not None:
            cap = min(self._remaining_read_time(), step.wait_limit_seconds)
            self._step_deadline = self.context.readiness_clock() + cap
        if step is not None and step.target_binding is not None:
            from aiqa.worker.android_bound_dispatch import BoundTap
            package = (self._case_context.target.android_package if self._case_context
                       else step.target_binding['package'])
            self._tap_guard = BoundTap(step, package, self.context.live_capture, self._read_checkpoint,
                                       self._remaining_read_time(), self.context.readiness_clock,
                                       self.context.readiness_pause)
            try:
                return checked(self._tap_guard.find(), None)
            except (ValueError, OSError, TimeoutError) as exc:
                raise self._tap_failure(exc) from exc
        steps = self.context.step_observations
        if steps:
            if step_index < 0 or step_index >= len(steps):
                raise _ReplayCaptureFailed("after_evidence_missing")
            before, after = steps[step_index]
            if before is None or not before.capture_ok or before.png == b"":
                raise _ReplayCaptureFailed("before_capture_failed")
            if after is None or not after.capture_ok or after.png == b"":
                raise _ReplayCaptureFailed("after_evidence_missing")
            return checked(before, after)

        live = self.context.live_capture
        if live is not None:
            condition=self._native_source.steps[step_index].readiness if self._native_source else None
            # The wait belongs to this tap, swipe, text, or key. It is not another action.
            if (self._native_source is not None and self.context.readiness_enabled
                and (condition is not None or previous_after is None)):
                from aiqa.environments.android_observation import AndroidGeometryError
                from aiqa.replay.readiness import wait_for_ready,wait_for_settled,ReadinessTimeout,ReadinessCancelled
                try:
                    timeout = self._remaining_read_time()
                    bounded = self._bounded_capture(live, timeout)
                    if condition is not None:
                        before=wait_for_ready(bounded,condition,self._read_checkpoint,timeout=timeout,
                            clock=self.context.readiness_clock,pause=self.context.readiness_pause)
                    else:
                        before=wait_for_settled(bounded,self._read_checkpoint,timeout=timeout,
                            clock=self.context.readiness_clock,pause=self.context.readiness_pause)
                except AndroidGeometryError as exc:
                    failure = _ReplayCaptureFailed('geometry_changed')
                    failure.frame = getattr(exc, 'last_observation', None)
                    raise failure from exc
                except (ReadinessTimeout,ReadinessCancelled) as exc:
                    failure = _ReplayCaptureFailed(exc.reason)
                    failure.frame = getattr(exc, 'last_observation', None)
                    raise failure from exc
                return checked(before,None)
            if previous_after is not None:
                before = previous_after
            elif self._prepared_frame is not None:
                before = self._prepared_frame
                self._prepared_frame = None
            else:
                try:
                    before = live()
                except Exception as exc:
                    raise _ReplayCaptureFailed("before_capture_failed") from exc
            if before is None or not before.capture_ok or before.png == b"":
                raise _ReplayCaptureFailed("before_capture_failed")
            return checked(before, None)

        if step_index > 0:
            raise _ReplayCaptureFailed("after_evidence_missing")
        before = self.context.before
        after = self.context.after
        if before is None or not before.capture_ok or before.png == b"":
            raise _ReplayCaptureFailed("before_capture_failed")
        if after is None or not after.capture_ok or after.png == b"":
            raise _ReplayCaptureFailed("after_evidence_missing")
        return checked(before, after)

    def _checks_can_continue(self, coverage):
        if 'check_expression' in self._case_context.to_document():
            from aiqa.domain.check_expressions import coverage_verdict
            return coverage_verdict(self._case_context, self.check_coverage, self._check_binding_pin) != 'FAIL'
        return not any(row.result.status == 'violated' for row in coverage)

    def _verify_and_heal(
        self,
        observation: Observation,
        *,
        healing_enabled: bool | None = None,
        approved_digest: str | None = None,
        action_index: int | None = None,
        total_actions: int | None = None,
    ) -> object:
        if self.context.require_case_context:
            from aiqa.healing.service import ReplayVerifyHealResult, SeparateVerifyHealRecord
            from aiqa.worker.bound_check_evaluation import evaluate_bound_checks
            coverage = evaluate_bound_checks(self._case_context,self._check_binding_pin,self._native_source,
                action_index=action_index,total_actions=total_actions,observed_at=observation.captured_at,
                hierarchy_observer=self.context.hierarchy_observer,checkpoint=self._read_checkpoint,
                prepared=getattr(self, '_prepared_observation', None),
                timeout=self._remaining_read_time(),visual=lambda check,phase,step:self._visual_check(check,observation))
            self.check_coverage += coverage
            digest = self.context.approved_digest if approved_digest is None else approved_digest
            # Coverage is not a runtime target binding or a verifier/healer grant.
            # Unknown required checks stay inconclusive; no product FAIL is invented.
            # Unknown keeps the sealed plan moving and stays inconclusive. A violation stops it.
            return ReplayVerifyHealResult(tuple(row.result for row in coverage),
                SeparateVerifyHealRecord('', '', False, False, 'not_run', 0, 0, digest, digest),
                self._checks_can_continue(coverage))

        from aiqa.healing.service import ReplayVerifyHealResult, SeparateVerifyHealRecord
        digest = self.context.approved_digest if approved_digest is None else approved_digest
        # Legacy local replay permits explicit deterministic checks on the final
        # screen only. Pinned runs above always use the server-owned check set.
        if self.context.checks and action_index == total_actions and self._case_context is None:
            from aiqa.worker.runner import verify_and_heal_after_replay
            if (any(getattr(check, "method", None) != "deterministic" for check in self.context.checks)
                    or self.context.verify_broker is None or self.context.verify_control is None):
                return ReplayVerifyHealResult((),
                    SeparateVerifyHealRecord("check_policy_missing", "", False, False, "not_run", 0, 0, digest, digest), False)
            return verify_and_heal_after_replay(
                checks=self.context.checks, observation=observation, control=self.context.verify_control,
                broker=self.context.verify_broker, transport=self.context.verify_transport,
                healing_enabled=False, heal_budget_remaining=0,
                approved_failure_reason=self.context.approved_failure_reason,
                healable_check_id=self.context.healable_check_id, approved_package_digest=digest,
            )
        return ReplayVerifyHealResult((),
            SeparateVerifyHealRecord('', '', False, False, 'not_run', 0, 0, digest, digest), True)

    def _visual_check(self,check,observation):
        from aiqa.worker.http_client import WorkerHttpError
        client=self.context.verification_client
        if client is None or self._current_after_artifact is None:
            return {'status':'unknown','reason':'verifier_not_connected'}
        self._read_checkpoint();claim=self._active_claim
        try:
            response=client.evaluate_replay_check(payload={'project_id':claim['project_id'],'job_id':claim['job_id'],
                'attempt_id':claim['attempt_id'],'generation':claim['generation'],'action_id':self._current_action_id,
                'check_id':check.id,'artifact_id':self._current_after_artifact,
                'image_hash':'sha256:'+hashlib.sha256(observation.png).hexdigest(),
                'geometry':asdict(observation.geometry),'captured_at':observation.captured_at},
                idempotency_key='verify:'+claim['attempt_id']+':'+check.id)
            self._read_checkpoint()
            self.verifier_calls+=int(response.get('provider_dispatched') is True and not response.get('replayed'))
            return response['result']
        except (WorkerHttpError,KeyError,ValueError):
            return {'status':'unknown','reason':'verifier_unavailable'}


def _replay_plan_lines(plan: str) -> tuple[str, ...]:
    """Split a sealed multi-line Mobile-Agent plan into one action per step."""

    if type(plan) is not str:
        return ()
    return tuple(line.strip() for line in plan.splitlines() if line.strip() != "")


class _ReplayCaptureFailed(Exception):
    def __init__(self, reason: str, *, ambiguous: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.ambiguous = ambiguous


def _fail_closed(
    _reason: str,
    *,
    evidence_complete: bool = True,
    ambiguous: bool = False,
) -> HandlerResult:
    outcome = "cancelled" if _reason == "cancelled" else "error"
    return HandlerResult(
        actions=0,
        outcome=outcome,
        evidence_complete=evidence_complete,
        ambiguous_dispatch=ambiguous,
        review_pending=False,
    )
