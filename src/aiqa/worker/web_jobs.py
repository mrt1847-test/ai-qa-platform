"""Web recording/replay job handlers for the independent worker runtime.

Importing this module does not open a browser, CDP, or a real VM.
"""

from __future__ import annotations

import binascii
import struct
import time
import zlib
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import UUID, uuid4

from aiqa.adapters.cuawright_web import (
    CuawrightRejected,
    CuawrightWebAdapter,
    WebContractPackage,
    build_web_contract_package,
    load_web_contract_package,
    make_recording_manifest,
    persist_web_contract_package,
)
from aiqa.contracts.actions import CaptureGeometry, Observation
from aiqa.contracts.evidence import EvidenceEnvelope
from aiqa.replay.driver import ApprovedWebPackage
from aiqa.worker.android_jobs import (
    ClaimReplayPin,
    PurposeRoutedHandler,
    android_evidence_artifacts,
    android_evidence_events,
    resolve_claim_replay_pin,
)
from aiqa.worker.control import RemoteLeaseGuard
from aiqa.worker.dispatch_journal import DispatchJournal, JournalWriteError
from aiqa.worker.isolated_web import (
    admit_recording_channel,
    bind_web_vm_transport,
    require_web_ready,
)
from aiqa.worker.runner import MonotonicInstant
from aiqa.worker.runtime import HandlerResult, InertHandler, JobHandler
from aiqa.worker.spool import EvidenceSpool
from aiqa.worker.web_isolation_backend import (
    IsolationConfig,
    IsolationProof,
    IsolationRejected,
    WebIsolationGate,
    fixture_backend,
)
from aiqa.worker.web_vm_transport import (
    GuestIpcLimits,
    LocalGuestProcess,
    WebGuestEntryBinding,
    WebVmTransport,
    spawn_local_guest_process,
)

_DEFAULT_PROOF_SECRET = b"fixture-web-proof-secret!!"
_DEFAULT_FIXTURE_TRAJECTORY: dict[str, object] = {
    "complete": True,
    "steps": [
        {
            "hook": "hook.web.code_output.step_script",
            "code": "qa_runtime.click('#go')",
            "summary": {"type": "click", "selector": "#go"},
        }
    ],
}

# Sanitized before/after events/files for WorkerRuntime server commit (same wire as Android).
web_evidence_events = android_evidence_events
web_evidence_artifacts = android_evidence_artifacts


def resolve_web_claim_origin(
    claim: dict[str, Any],
    *,
    approved_origin: str,
) -> dict[str, Any]:
    """Attach the worker's approved HTTPS origin when the claim snapshot omits it."""

    if type(approved_origin) is not str or not approved_origin.startswith("https://"):
        return claim
    snapshot = claim.get("snapshot")
    if type(snapshot) is not dict:
        return claim
    present = str(snapshot.get("origin") or "")
    if present == approved_origin:
        return claim
    if present != "":
        return claim
    enriched = dict(snapshot)
    enriched["origin"] = approved_origin
    return {**claim, "snapshot": enriched}


def resolve_web_claim_replay_pin(snapshot: dict[str, Any]) -> ClaimReplayPin:
    """Prefer claim-fixed Web package references over handler context defaults."""

    return resolve_claim_replay_pin(snapshot)


def trajectory_from_claim_intent(
    snapshot: dict[str, Any],
    fallback: dict[str, object],
) -> dict[str, object]:
    """Prefer server-frozen intent steps when the claim carries a recording intent."""

    intent = snapshot.get("intent")
    if type(intent) is not dict:
        return fallback
    steps = intent.get("steps")
    if type(steps) is not list or not steps:
        return fallback
    converted: list[dict[str, object]] = []
    for item in steps:
        if type(item) is not dict:
            continue
        if "hook" in item and "code" in item:
            converted.append(dict(item))
            continue
        # Intent steps may be structured objectives; keep fallback when unusable.
        return fallback
    if not converted:
        return fallback
    return {"complete": True, "steps": converted}


_REPLAY_PURPOSES = frozenset({"trial", "regression"})
BrowserRunner = Callable[[object], None]


@dataclass
class WebRecordingContext:
    """Per-attempt Web recording inputs. Authoring/IPC runs only after ACK gates."""

    approved_origin: str
    trajectory: dict[str, object]
    before: Observation
    after: Observation | None
    proof: IsolationProof
    now: datetime
    lease_remaining_seconds: float = 60.0
    mono_seconds: float = 100.0
    guest_process: LocalGuestProcess | None = None
    channel: str = "ipc"
    endpoint_id: str = ""
    package_root: Path | None = None
    package_id: str | None = None
    revision: str = "lock-1"


@dataclass
class WebRecordingHandler:
    """Claim snapshot → ready/lease/journal → CUAWright extract + guest IPC recording steps."""

    adapter: CuawrightWebAdapter
    transport: WebVmTransport
    gate: WebIsolationGate
    guard: RemoteLeaseGuard
    journal: DispatchJournal
    spool: EvidenceSpool
    context: WebRecordingContext
    evidence_commits: list[dict[str, object]] = field(default_factory=list)
    authoring_dispatches: int = 0
    raw_sources_held: int = 0
    approval_digests: list[str] = field(default_factory=list)
    persisted_packages: list[WebContractPackage] = field(default_factory=list)

    def handle(self, claim: dict[str, Any]) -> HandlerResult:
        snapshot = claim.get("snapshot")
        if type(snapshot) is not dict:
            return _fail_closed("snapshot_missing")
        if str(snapshot.get("purpose", "")) != "recording":
            return _fail_closed("wrong_purpose")

        origin = str(snapshot.get("origin") or "")
        if origin == "" or origin != self.context.approved_origin:
            return _fail_closed("origin_mismatch")

        attempt_id = str(claim.get("attempt_id") or "")
        if attempt_id == "":
            return _fail_closed("attempt_missing")

        try:
            admit_recording_channel(self.context.channel)
        except ValueError:
            return _fail_closed("channel_refused", evidence_complete=False)

        if self.context.channel != "ipc":
            return _fail_closed("direct_cdp_refused", evidence_complete=False)

        now = MonotonicInstant(self.context.mono_seconds)
        self.guard.note_heartbeat(now)
        decision = self.guard.authorize(
            now,
            self.context.lease_remaining_seconds,
            phase="before_dispatch",
        )
        if not decision.allowed:
            return _fail_closed("lease_expired", evidence_complete=False)

        after = self.context.after
        if after is None or not after.capture_ok:
            return _fail_closed("after_evidence_missing", evidence_complete=False)

        if self.transport.session is None or not self.transport.session.alive:
            endpoint = self.context.endpoint_id or str(
                snapshot.get("endpoint_id") or next(iter(self.transport.config.approved_endpoints))
            )
            try:
                self.transport.connect(
                    endpoint,
                    self.context.proof,
                    now=self.context.now,
                    guest_process=self.context.guest_process,
                    open_channel=self.context.guest_process is not None,
                )
            except IsolationRejected:
                return _fail_closed("web_not_ready", evidence_complete=False)
        if not self.transport.web_ready(now=self.context.now):
            return _fail_closed("web_not_ready", evidence_complete=False)
        if not require_web_ready(self.gate.web_ready(self.context.proof, now=self.context.now)):
            return _fail_closed("proof_unverified", evidence_complete=False)

        action_id = str(snapshot.get("action_id") or f"web-rec-{attempt_id}")
        if self.journal.is_ambiguous(attempt_id, action_id):
            return HandlerResult(
                actions=0,
                outcome="error",
                evidence_complete=False,
                ambiguous_dispatch=True,
            )

        try:
            self.journal.append(attempt_id, action_id, "planned")
            self.journal.append(attempt_id, action_id, "dispatch_started")
        except JournalWriteError:
            return _fail_closed("journal_blocked", evidence_complete=False)

        trajectory = trajectory_from_claim_intent(snapshot, self.context.trajectory)
        try:
            bundle = self.adapter.extract_trajectory(trajectory)
        except CuawrightRejected:
            self.journal.mark_started_only_unknown(attempt_id, action_id)
            return _fail_closed("trajectory_rejected", evidence_complete=False, ambiguous=True)

        self.raw_sources_held = len(bundle.raw_sources)
        if not bundle.package_ready:
            return _fail_closed("package_not_ready", evidence_complete=False)

        for summary in bundle.summaries:
            body: dict[str, object] = {"type": summary.action_type, "selector": summary.selector}
            if summary.value:
                body["value"] = summary.value
            try:
                self.transport.dispatch_ipc({"kind": "ipc", "payload": body}, now=self.context.now)
            except IsolationRejected:
                self.journal.mark_started_only_unknown(attempt_id, action_id)
                return _fail_closed("ipc_rejected", evidence_complete=False, ambiguous=True)
            self.authoring_dispatches += 1

        revision = str(snapshot.get("revision") or self.context.revision or "lock-1")
        attempt_uuid = _attempt_uuid(attempt_id)
        before_receipt = self.spool.append(
            EvidenceEnvelope(attempt_uuid, 1, self.context.before.png, "before", self.context.before.captured_at)
        )
        after_receipt = self.spool.append(
            EvidenceEnvelope(attempt_uuid, 2, after.png, "after", after.captured_at)
        )
        draft = self.adapter.build_approval_package(
            bundle,
            origin=self.context.approved_origin,
            revision=revision,
            manifest=make_recording_manifest(raw_source=bundle.reviewable_source),
            lock_hash=revision,
            evidence_before=(before_receipt.payload_hash,),
            evidence_after=(after_receipt.payload_hash,),
        )
        self.approval_digests.append(draft.digest)

        package = build_web_contract_package(
            self.adapter,
            trajectory,
            origin=self.context.approved_origin,
            revision=revision,
            evidence_before=(before_receipt.payload_hash,),
            evidence_after=(after_receipt.payload_hash,),
            package_id=self.context.package_id or str(uuid4()),
        )
        # Keep digest identical to the approval draft used for claim pins.
        package = WebContractPackage(
            package_id=package.package_id,
            digest=draft.digest,
            revision=draft.revision,
            origin=draft.origin,
            trajectory=trajectory,
            step_code_digests=package.step_code_digests,
            evidence_before=draft.evidence_before,
            evidence_after=draft.evidence_after,
            reviewable_source=bundle.reviewable_source,
        )
        if self.context.package_root is not None:
            persist_web_contract_package(self.context.package_root, package)
        self.persisted_packages.append(package)

        try:
            self.journal.append(attempt_id, action_id, "acknowledged")
            self.journal.append(attempt_id, action_id, "observed")
        except JournalWriteError:
            return _fail_closed("journal_observe_failed", evidence_complete=False, ambiguous=True)

        self.evidence_commits.append(
            {
                "attempt_id": attempt_id,
                "action_id": action_id,
                "before_ref": before_receipt.payload_hash,
                "after_ref": after_receipt.payload_hash,
                "sanitized": True,
                "review_pending": True,
                "raw_source_digest": bundle.source_digest,
                "approval_digest": draft.digest,
                "package_id": package.package_id,
                "step_code_digests": list(package.step_code_digests),
            }
        )
        events = web_evidence_events(
            attempt_id=attempt_id,
            before=self.context.before,
            after=after,
            action_id=action_id,
        )
        artifacts = web_evidence_artifacts(
            attempt_id=attempt_id,
            action_id=action_id,
            before=self.context.before,
            after=after,
        )
        source_hashes = (
            *package.step_code_digests,
            before_receipt.payload_hash,
            after_receipt.payload_hash,
        )
        return HandlerResult(
            actions=self.authoring_dispatches,
            outcome="completed",
            evidence_complete=True,
            ambiguous_dispatch=False,
            final_seq=len(events),
            last_ack_seq=0,
            last_ack_hash="",
            evidence_events=events,
            evidence_artifacts=artifacts,
            source_artifact_hashes=source_hashes,
            review_pending=True,
        )


@dataclass
class WebReplayContext:
    """Approved immutable Web package for trial/regression. Replay actor AI stays 0."""

    approved: ApprovedWebPackage
    bundle_source: dict[str, object]
    before: Observation
    after: Observation | None
    proof: IsolationProof
    now: datetime
    lease_remaining_seconds: float = 60.0
    mono_seconds: float = 100.0
    cancelled: bool = False
    runner: BrowserRunner | None = None
    healing_enabled: bool = False
    heal_budget_remaining: int = 0
    checks: tuple[object, ...] = ()
    verify_broker: object | None = None
    verify_transport: object | None = None
    verify_control: object | None = None
    healable_check_id: str | None = None
    approved_failure_reason: str | None = None
    healing_context: object | None = None
    heal_observation: Observation | None = None
    worker_model_call: object | None = None
    package_root: Path | None = None
    observe: Callable[[], Observation] | None = None
    healing_client: object | None = None
    row_session_factory: Callable | None = None


@dataclass
class WebReplayHandler:
    """Replay approved Web package through TrustedWebDriver. Actor AI 0; shared verify/heal port."""

    adapter: CuawrightWebAdapter
    gate: WebIsolationGate
    guard: RemoteLeaseGuard
    journal: DispatchJournal
    spool: EvidenceSpool
    context: WebReplayContext
    stopped_reason: str = ""
    dispatch_count: int = 0
    actor_ai_calls: int = 0
    healer_calls: int = 0
    verifier_calls: int = 0
    recovery_reason: str = ""
    original_failure: str = ""
    package_digest_after: str = ""

    def handle(self, claim: dict[str, Any]) -> HandlerResult:
        from contextlib import ExitStack
        from aiqa.contracts.diagnostics import diagnostics
        self.recovery_reason = ''
        original = self.context
        try:
            with ExitStack() as sessions:
                result = self._handle(claim, sessions)
                return replace(result, diagnostics=diagnostics(self))
        finally:
            self.context = original

    def _handle(self, claim, sessions):
        self.stopped_reason = ""
        started = time.monotonic()
        self.healer_calls = self.verifier_calls = self.dispatch_count = self.actor_ai_calls = 0
        self.original_failure = self.package_digest_after = ""
        snapshot = claim.get("snapshot")
        if type(snapshot) is not dict:
            return _fail_closed("snapshot_missing")
        purpose = str(snapshot.get("purpose", ""))
        if purpose not in _REPLAY_PURPOSES:
            return _fail_closed("wrong_purpose")
        if self.context.cancelled or snapshot.get("cancel_requested") is True:
            return _fail_closed("cancelled", evidence_complete=False)

        from aiqa.worker.case_context import CaseContextRejected, has_dataset, resolve_claim_case_context
        inputs = ()
        if type(snapshot.get("case_context")) is dict and "check_expression" in snapshot["case_context"]:
            self.stopped_reason = 'precondition_failed'
            return _fail_closed(self.stopped_reason, evidence_complete=False)
        if has_dataset(snapshot):
            try:
                context = resolve_claim_case_context(claim, required=True)
                inputs = context.to_document().get("row_inputs", ())
                if context.target.kind != "web":
                    raise CaseContextRejected("Web target is required")
            except CaseContextRejected:
                self.stopped_reason = "case_context_invalid"
                return _fail_closed(self.stopped_reason, evidence_complete=False)

        pin = resolve_web_claim_replay_pin(snapshot)
        approved = self.context.approved
        bundle_source = self.context.bundle_source
        if pin.package_id is not None and self.context.package_root is not None:
            try:
                loaded = load_web_contract_package(self.context.package_root, pin.package_id)
            except CuawrightRejected:
                return _fail_closed("package_missing", evidence_complete=False)
            if pin.package_hash is not None and loaded.digest != pin.package_hash:
                return _fail_closed("digest_changed", evidence_complete=False)
            approved = ApprovedWebPackage(loaded.digest, loaded.revision, loaded.origin)
            bundle_source = loaded.trajectory
        elif pin.package_hash is not None:
            approved = ApprovedWebPackage(pin.package_hash, approved.revision, approved.origin)

        healing_enabled = self.context.healing_enabled
        if pin.healing_enabled is not None:
            healing_enabled = pin.healing_enabled
        try:
            from aiqa.worker.healing_pin import resolve_claim_healing_pin
            from aiqa.worker.replay_limits import resolve_replay_limits
            healing_pin = resolve_claim_healing_pin(snapshot)
            replay_limits = resolve_replay_limits(snapshot, worker_actions=50, worker_seconds=None)
        except ValueError:
            self.stopped_reason = "replay_pin_invalid"
            return _fail_closed(self.stopped_reason, evidence_complete=False)
        if purpose == "trial":
            healing_enabled = False
        elif healing_pin.enabled:
            healing_enabled = True
        if healing_enabled and self.context.healing_client is None:
            self.stopped_reason = "healing_runtime_unavailable"
            return _fail_closed(self.stopped_reason, evidence_complete=False)

        origin = str(snapshot.get("origin") or "")
        pinned_origin = (snapshot.get("limits") or {}).get("origin") if isinstance(snapshot.get("limits"),dict) else None
        if origin == "" or origin != approved.origin or (pinned_origin is not None and origin != pinned_origin):
            return _fail_closed("origin_mismatch", evidence_complete=False)

        presented = str(
            pin.package_hash
            or snapshot.get("digest")
            or snapshot.get("approved_digest")
            or ""
        )
        if presented != approved.digest:
            return _fail_closed("digest_changed", evidence_complete=False)

        revision = str(snapshot.get("revision") or "")
        if revision and revision != approved.revision:
            return _fail_closed("revision_changed", evidence_complete=False)

        if snapshot.get("channel") == "cdp" or snapshot.get("direct_cdp") is True:
            return _fail_closed("direct_cdp_refused", evidence_complete=False)

        if not require_web_ready(self.gate.web_ready(self.context.proof, now=self.context.now)):
            return _fail_closed("proof_unverified", evidence_complete=False)

        attempt_id = str(claim.get("attempt_id") or "")
        if attempt_id == "":
            return _fail_closed("attempt_missing")

        now = MonotonicInstant(self.context.mono_seconds)
        self.guard.note_heartbeat(now)
        decision = self.guard.authorize(
            now,
            self.context.lease_remaining_seconds,
            phase="before_dispatch",
        )
        if not decision.allowed:
            return _fail_closed("lease_expired", evidence_complete=False)

        after = self.context.after
        observe = self.context.observe
        if (after is None and observe is None) or (after is not None and not after.capture_ok):
            self.original_failure = "after_evidence_missing"
            return _fail_closed("after_evidence_missing", evidence_complete=False)

        action_id = str(snapshot.get("action_id") or f"web-replay-{attempt_id}")
        if self.journal.is_ambiguous(attempt_id, action_id):
            return HandlerResult(
                actions=0,
                outcome="error",
                evidence_complete=False,
                ambiguous_dispatch=True,
            )

        try:
            self.journal.append(attempt_id, action_id, "planned")
        except JournalWriteError:
            return _fail_closed("journal_blocked", evidence_complete=False)

        try:
            bundle = self.adapter.extract_trajectory(bundle_source)
            live = str(snapshot.get("live_source") or bundle.reviewable_source)
            self.adapter.assert_replay_source_unchanged(bundle, live)
            if replay_limits is not None and len(bundle.summaries) > replay_limits.max_actions:
                self.stopped_reason = "action_budget"
                return _fail_closed(self.stopped_reason, evidence_complete=False)
            if has_dataset(snapshot):
                from aiqa.domain.row_inputs import web_inputs
                try:
                    bundle = web_inputs(bundle, inputs)
                except ValueError:
                    self.stopped_reason = "dataset_input_mismatch"
                    return _fail_closed(self.stopped_reason, evidence_complete=False)
                if self.context.row_session_factory is None:
                    self.stopped_reason = "row_isolation_unavailable"
                    return _fail_closed(self.stopped_reason, evidence_complete=False)
                try:
                    page = self.context.row_session_factory()
                    sessions.callback(page.close)
                    self.context = replace(self.context, before=page.capture(), after=None,
                                           runner=page.as_runner(), observe=page.capture)
                except Exception:
                    self.stopped_reason = "row_isolation_unavailable"
                    return _fail_closed(self.stopped_reason, evidence_complete=False)
                observe, after = self.context.observe, None
            requested_view = snapshot.get("limits", {}).get("web_viewport")
            if requested_view is not None:
                geo = self.context.before.geometry
                if (type(requested_view) is not dict or geo is None
                        or any(type(v) is not int for v in requested_view.values())
                        or requested_view != {"width": geo.physical_width, "height": geo.physical_height}):
                    self.stopped_reason = "viewport_mismatch"
                    return _fail_closed(self.stopped_reason, evidence_complete=False)
            if healing_enabled and not self._recover_web_locator(
                    action_id, attempt_id, healing_pin.policy, replay_limits.timeout_seconds if replay_limits else None, started):
                self.stopped_reason = "replay_rejected"
                return _fail_closed(self.stopped_reason, evidence_complete=False)
            runner = self.context.runner
            if getattr(runner, "supports_checkpoint", False) is True:
                original_runner = runner
                timeout = replay_limits.timeout_seconds if replay_limits else 600
                deadline = started + min(timeout, self.context.lease_remaining_seconds - self.guard.action_margin_seconds)
                def checkpoint():
                    if self.context.cancelled or time.monotonic() >= deadline:
                        return False
                    control = self.context.verify_control
                    return control is None or control.checkpoint().allowed is True

                def runner(action):
                    original_runner(action, checkpoint=checkpoint,
                                    wait_seconds=replay_limits.element_wait_seconds if replay_limits else None)
            self.journal.append(attempt_id, action_id, "dispatch_started")
            results = self.adapter.run_allowlisted_steps(
                bundle,
                approved=approved,
                gate=self.gate,
                proof=self.context.proof,
                before=self.context.before,
                after=after,
                spool=self.spool.root,
                now=self.context.now,
                presented_digest=presented,
                presented_revision=revision or approved.revision,
                page_origin=origin,
                runner=runner,
                observe=observe,
            )
        except CuawrightRejected as exc:
            unknown = self.journal.mark_started_only_unknown(attempt_id, action_id) == "unknown"
            self.original_failure = str(exc.reason)
            return _fail_closed("replay_rejected", evidence_complete=False, ambiguous=unknown)

        if after is None and observe is not None:
            # Final post-action evidence comes from the owned browser, not a pre-made fixture.
            try:
                after = observe()
            except Exception:
                self.journal.mark_started_only_unknown(attempt_id, action_id)
                self.original_failure = "after_evidence_missing"
                return _fail_closed("after_evidence_missing", evidence_complete=False, ambiguous=True)
        assert after is not None

        self.dispatch_count += len(results)
        self.actor_ai_calls = sum(item.ai_calls for item in results)
        self.package_digest_after = approved.digest
        if self.actor_ai_calls != 0:
            return _fail_closed("actor_ai_forbidden", evidence_complete=False)

        try:
            self.journal.append(attempt_id, action_id, "acknowledged")
            self.journal.append(attempt_id, action_id, "observed")
        except JournalWriteError:
            return _fail_closed("journal_observe_failed", evidence_complete=False, ambiguous=True)

        if purpose == "trial":
            healing_enabled = False
        verify_ok = True
        if self.context.checks:
            # Managed recovery is limited to the unsent locator lookup above.
            local_healing = healing_enabled and not self.healer_calls and not healing_pin.enabled
            verify = self._verify_and_heal(after, healing_enabled=local_healing)
            self.package_digest_after = str(verify.record.package_digest_after)
            self.healer_calls += int(verify.record.healer_calls)
            self.verifier_calls = int(verify.record.verifier_calls)
            if verify.record.original_failure:
                self.original_failure = str(verify.record.original_failure)
            verify_ok = bool(verify.success)

        events = web_evidence_events(
            attempt_id=attempt_id,
            before=self.context.before,
            after=after,
            action_id=action_id,
        )
        hashes = tuple(str(event["payload_hash"]) for event in events)
        if not verify_ok:
            return HandlerResult(
                actions=len(results),
                outcome="error",
                evidence_complete=True,
                ambiguous_dispatch=False,
                final_seq=len(events),
                last_ack_seq=0,
                last_ack_hash="",
                evidence_events=events,
                source_artifact_hashes=hashes,
            )
        return HandlerResult(
            actions=len(results),
            outcome="completed",
            evidence_complete=True,
            ambiguous_dispatch=False,
            final_seq=len(events),
            last_ack_seq=0,
            last_ack_hash="",
            evidence_events=events,
            source_artifact_hashes=hashes,
        )

    def _recover_web_locator(self, action_id, attempt_id, policy, timeout, started) -> bool:
        """Authorize the original steps once, or refuse a non-locator failure. No second click."""

        client = self.context.healing_client
        if client is None:
            return True
        try:
            reason = client.lookup(action_id=action_id, observation=self.context.before)
        except Exception:
            return False
        if not reason:
            return True
        from aiqa.healing.recovery import request_locator_recovery
        def checkpoint():
            if self.context.cancelled or any(state in {"dispatch_started", "unknown", "acknowledged", "observed"}
                                             for state in self.journal.states(action_id, attempt_id)):
                return False
            control = self.context.verify_control
            return control is None or control.checkpoint().allowed is True

        elapsed = time.monotonic() - started
        decision = request_locator_recovery(
            client=client, policy=policy, action_id=action_id, reason=reason,
            observation=self.context.before, checkpoint=checkpoint,
            job_seconds=(timeout or 30) - elapsed,
            lease_seconds=self.context.lease_remaining_seconds - elapsed - self.guard.action_margin_seconds,
            clock=time.monotonic,
        )
        self.healer_calls += decision.healer_calls
        self.recovery_reason = decision.reason
        self.original_failure = reason
        if not decision.dispatch_once or decision.changes_original_result:
            return False
        return True

    def _verify_and_heal(self, observation: Observation, *, healing_enabled: bool) -> object:
        from aiqa.worker.runner import verify_and_heal_after_replay
        from aiqa.models.broker import ModelBroker, ModelTransport
        from aiqa.validation.web_dom import scoped_selector

        # An unconfigured worker may compare locally but has no model grants.
        broker = self.context.verify_broker or ModelBroker("local", (), (), ())
        if (self.context.observe and not self.context.cancelled and observation.capture_ok
                and observation.png and observation.dom.lstrip().startswith("<")
                and any(c.method != "ai_visual" and scoped_selector(c.subject) for c in self.context.checks)):
            try:
                second = self.context.observe()
            except (ValueError, RuntimeError, OSError):
                second = None
            if (second and second.capture_ok and second.platform == observation.platform == "web"
                    and second.observation_id != observation.observation_id
                    and second.dom == observation.dom and second.png == observation.png
                    and not self.context.cancelled and "occluded" not in second.messages):
                observation = replace(observation, stable_dom=True)
            else:
                observation = replace(observation, capture_ok=False)
        return verify_and_heal_after_replay(
            checks=self.context.checks,
            observation=observation,
            control=self.context.verify_control or _AllowVerify(),
            broker=broker,
            transport=self.context.verify_transport or ModelTransport(),
            healing_enabled=healing_enabled,
            heal_budget_remaining=self.context.heal_budget_remaining,
            approved_failure_reason=self.context.approved_failure_reason,
            healable_check_id=self.context.healable_check_id,
            approved_package_digest=self.context.approved.digest,
            healing_context=self.context.healing_context,
            heal_observation=self.context.heal_observation
            if self.context.heal_observation is not None
            else observation,
            worker_model_call=self.context.worker_model_call,
        )


class _AllowVerify:
    def checkpoint(self) -> object:
        from aiqa.contracts.jobs import ControlDecision

        return ControlDecision(True, "before_model")

    def allow_model_action(self, *, late: bool) -> object:
        from aiqa.contracts.jobs import ControlDecision

        return ControlDecision(not late, "before_model")


def register_web_handlers(
    *,
    recording: WebRecordingHandler | None = None,
    replay: WebReplayHandler | None = None,
    other: dict[str, JobHandler] | None = None,
) -> PurposeRoutedHandler:
    """Attach Web recording and/or trial/regression handlers for prepared adapters."""

    routes: dict[str, JobHandler] = {}
    if recording is not None:
        routes["recording"] = recording
    if replay is not None:
        routes["trial"] = replay
        routes["regression"] = replay
    if other:
        routes.update(other)
    return PurposeRoutedHandler(routes, default=InertHandler())


def assemble_web_worker_handlers(
    *,
    recording: WebRecordingHandler | None = None,
    replay: WebReplayHandler | None = None,
    other: dict[str, JobHandler] | None = None,
) -> PurposeRoutedHandler:
    """Register prepared Web handlers for the worker process entry."""

    return register_web_handlers(recording=recording, replay=replay, other=other)


@dataclass
class AssembledWebWorker:
    """Worker-entry Web stack: handlers stay inert until proof and origin gates pass."""

    handler: PurposeRoutedHandler
    gate: WebIsolationGate
    transport: WebVmTransport
    proof: IsolationProof
    approved_origin: str
    endpoint_id: str
    guest: LocalGuestProcess | None = None
    recording: WebRecordingHandler | None = None
    replay: WebReplayHandler | None = None
    page_session: Any | None = None
    owns_page_session: bool = False

    def close(self) -> None:
        close = getattr(self.transport, "close", None)
        if close is not None:
            close()
        if self.owns_page_session and self.page_session is not None:
            page_close = getattr(self.page_session, "close", None)
            if page_close is not None:
                page_close()
        if self.guest is not None:
            self.guest.terminate()


def fixture_web_observation(*, platform: str = "web") -> Observation:
    """Minimal capture used when assembling fixture Web handlers without a live page."""

    return Observation(
        str(uuid4()),
        datetime.now(timezone.utc).isoformat(),
        CaptureGeometry(24, 48, 24, 48, "identity", 0, (0, 0, 24, 48)),
        _fixture_png(),
        "<button id='go'>Go</button>",
        "",
        (),
        "",
        True,
        platform,
    )


def build_fixture_web_gate(
    *,
    approved_origin: str,
    proof_secret: bytes | None = None,
) -> WebIsolationGate:
    """Fixture isolation gate bound to the dedicated approved origin from execution settings."""

    secret = proof_secret if proof_secret is not None else _DEFAULT_PROOF_SECRET
    if len(secret) < 16:
        raise ValueError("web proof secret must be at least 16 bytes")
    if type(approved_origin) is not str or not approved_origin.startswith("https://"):
        raise ValueError("approved origin must be https")
    return WebIsolationGate(
        IsolationConfig(
            backend=fixture_backend(allowed_origins=(approved_origin,)),
            proof_secret=secret,
        )
    )


def assemble_web_worker_from_entry_binding(
    binding: WebGuestEntryBinding,
    *,
    runtime_root: Path,
    proof_secret: bytes | None = None,
    now: datetime | None = None,
    spawn_guest: bool = True,
    connect_deadline_seconds: float = 2.0,
    request_deadline_seconds: float = 2.0,
    approved_digest: str = "",
    approved_revision: str = "lock-1",
    trajectory: dict[str, object] | None = None,
    proof: IsolationProof | None = None,
    before: Observation | None = None,
    after: Observation | None = None,
    browser_session: Any | None = None,
    page_session: Any | None = None,
    browser_transport: Any | None = None,
    row_session_factory: Callable | None = None,
    fixture_html: str | None = None,
) -> AssembledWebWorker:
    """Read approved guest endpoint + origin and assemble recording/replay handlers.

    The execution port defaults to an owned ``TrustedBrowserSession`` (RX-76).
    ``browser_session``/``page_session`` inject any session exposing
    ``capture()``/``as_runner()`` (e.g. a test ``LocalPageSession``);
    ``browser_transport`` injects a CDP transport for the default session.

    Guest IPC stays fail-closed until a verified proof admits web_ready. Real VM
    security acceptance remains RX-22.
    """

    from aiqa.environments.web_browser import TrustedBrowserSession, default_fixture_html

    injected = browser_session if browser_session is not None else page_session
    if injected is not None and browser_transport is not None:
        raise ValueError("inject either a session or a transport, not both")
    owns_session = injected is None
    if injected is None:
        injected = TrustedBrowserSession.open(
            origin=binding.approved_origin,
            html=fixture_html if fixture_html is not None else default_fixture_html(binding.approved_origin),
            transport=browser_transport,
        )
    page = injected

    instant = now if now is not None else datetime.now(timezone.utc)
    gate = build_fixture_web_gate(
        approved_origin=binding.approved_origin,
        proof_secret=proof_secret,
    )
    issued = proof if proof is not None else gate.issue_proof(now=instant)
    guest: LocalGuestProcess | None = None
    bindings: tuple[object, ...] = ()
    if spawn_guest:
        guest = spawn_local_guest_process(
            endpoint_id=binding.endpoint_id,
            peer_token=binding.peer_token,
        )
        bindings = (guest.binding,)
    transport = bind_web_vm_transport(
        gate,
        approved_endpoints=(binding.endpoint_id,),
        limits=GuestIpcLimits(
            connect_deadline_seconds=connect_deadline_seconds,
            request_deadline_seconds=request_deadline_seconds,
        ),
        bindings=bindings,
    )
    assert isinstance(transport, WebVmTransport)

    spool = EvidenceSpool(runtime_root / "spool")
    journal = DispatchJournal(runtime_root / "journal.jsonl")
    adapter = CuawrightWebAdapter()
    obs_before = before if before is not None else page.capture()
    obs_after = after if after is not None else fixture_web_observation()
    traj = trajectory if trajectory is not None else dict(_DEFAULT_FIXTURE_TRAJECTORY)
    page_runner = page.as_runner()

    recording = WebRecordingHandler(
        adapter=adapter,
        transport=transport,
        gate=gate,
        guard=RemoteLeaseGuard(),
        journal=journal,
        spool=spool,
        context=WebRecordingContext(
            approved_origin=binding.approved_origin,
            trajectory=traj,
            before=obs_before,
            after=obs_after,
            proof=issued,
            now=instant,
            guest_process=guest,
            endpoint_id=binding.endpoint_id,
        ),
    )

    digest = approved_digest.strip()
    if digest == "":
        try:
            bundle = adapter.extract_trajectory(traj)
            draft = adapter.build_approval_package(
                bundle,
                origin=binding.approved_origin,
                revision=approved_revision,
                manifest=make_recording_manifest(raw_source=bundle.reviewable_source),
                lock_hash=approved_revision,
            )
            digest = draft.digest
        except CuawrightRejected:
            digest = "sha256:" + ("0" * 64)

    replay = WebReplayHandler(
        adapter=adapter,
        gate=gate,
        guard=RemoteLeaseGuard(),
        journal=DispatchJournal(runtime_root / "journal-replay.jsonl"),
        spool=EvidenceSpool(runtime_root / "spool-replay"),
        context=WebReplayContext(
            approved=ApprovedWebPackage(
                digest=digest,
                revision=approved_revision,
                origin=binding.approved_origin,
            ),
            bundle_source=traj,
            before=obs_before,
            after=after,
            proof=issued,
            now=instant,
            runner=page_runner,
            observe=page.capture,
            row_session_factory=row_session_factory or (
                (lambda: TrustedBrowserSession.open(origin=binding.approved_origin,
                   html=fixture_html or default_fixture_html(binding.approved_origin)))
                if owns_session and browser_transport is None else getattr(page, 'fresh_session', None)
            ),
        ),
    )
    handler = assemble_web_worker_handlers(recording=recording, replay=replay)
    return AssembledWebWorker(
        handler=handler,
        gate=gate,
        transport=transport,
        proof=issued,
        approved_origin=binding.approved_origin,
        endpoint_id=binding.endpoint_id,
        guest=guest,
        recording=recording,
        replay=replay,
        page_session=page,
        owns_page_session=owns_session,
    )


def _fixture_png(width: int = 24, height: int = 48) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", binascii.crc32(kind + body) & 0xFFFFFFFF)
        )

    row = b"\x00" + b"\x00" * width * 3
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )


def _attempt_uuid(attempt_id: str) -> UUID:
    try:
        return UUID(attempt_id)
    except ValueError:
        return uuid4()


def _fail_closed(
    _reason: str,
    *,
    evidence_complete: bool = True,
    ambiguous: bool = False,
) -> HandlerResult:
    return HandlerResult(
        actions=0,
        outcome="error",
        evidence_complete=evidence_complete,
        ambiguous_dispatch=ambiguous,
    )
