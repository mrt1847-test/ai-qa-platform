"""Locator recovery repeats one unsent action and leaves the original QA untouched."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from dataclasses import replace
from aiqa.adapters.mobile_agent_android import MobileAgentRejected
from aiqa.healing.targets import HealingProposal, TargetCandidate
from test_rx_34 import _claim, _observation, _replay


def _screen(observation):
    element = {"role":"button","name":"Save","container":"bar","resource_id":"com.example:id/save","text":"Save","context":"main","locator":"#save","visible":True,"enabled":True,"bounds":[0,0,4,4]}
    return replace(observation, dom=json.dumps({"elements":[element]}))


def _proposal():
    candidate = TargetCandidate("button","Save","bar","com.example:id/save","Save","main","#save","tap","","ok",(1,1),"typed")
    return HealingProposal("button","Save","bar","com.example:id/save","Save","main","#save","tap","","ok",candidate,True)


class Client:
    def __init__(self, calls=1):
        self.calls = calls
        self.events = []
        self.seconds = 5
        self.replayed = False
    def reserve(self, **kwargs):
        self.events.append("reserve")
        return SimpleNamespace(eligible=bool(self.calls), reserved_calls=self.calls, reserved_seconds=self.seconds,
                               replayed=self.replayed, episode_id=uuid4())
    def proposal(self, **kwargs):
        self.events.append('proposal')
        return _proposal()


def _enabled(monkeypatch):
    policy = SimpleNamespace(effective_enabled=True, effective_limits={
        "max_episodes_per_item": 1, "max_model_calls_per_item": 1, "max_seconds": 5})
    monkeypatch.setattr("aiqa.worker.android_replay.resolve_claim_healing_pin",
                        lambda snapshot: SimpleNamespace(enabled=True, policy=policy, binding=None))


def test_locator_failure_dispatches_the_original_action_once(tmp_path, monkeypatch):
    handler, calls = _replay(tmp_path)
    _enabled(monkeypatch)
    handler.context.healing_client = Client()
    handler.context.before = _screen(handler.context.before)
    handler.context.after = _screen(handler.context.after)
    original = handler.adapter.replay_step
    seen = []
    def step(**kwargs):
        seen.append(kwargs["plan_response"])
        if len(seen) == 1:
            raise MobileAgentRejected("target_not_found")
        return original(**kwargs)
    monkeypatch.setattr(handler.adapter, "replay_step", step)
    result = handler.handle(_claim(purpose="regression"))
    assert result.outcome == "completed" and result.actions == 1 and len(calls) == 1
    assert seen[0] == seen[1] and handler.healer_calls == 1 and handler.authoring_calls_seen == 0
    assert handler.original_failure == "target_not_found"


def test_sent_action_and_assertion_failure_are_not_retried(tmp_path, monkeypatch):
    handler, calls = _replay(tmp_path)
    _enabled(monkeypatch)
    handler.context.healing_client = Client()
    original = handler.adapter.replay_step
    def step(**kwargs):
        kwargs["before_native_send"]()
        raise MobileAgentRejected("target_not_found")
    monkeypatch.setattr(handler.adapter, "replay_step", step)
    sent = handler.handle(_claim(purpose="regression"))
    assert not handler.context.healing_client.events
    assert sent.actions == 0 and calls == [] and handler.healer_calls == 0

    handler, calls = _replay(tmp_path)
    _enabled(monkeypatch)
    handler.context.healing_client = Client()
    monkeypatch.setattr(handler.adapter, "replay_step", lambda **kwargs: (_ for _ in ()).throw(MobileAgentRejected("text_mismatch")))
    denied = handler.handle(_claim(purpose="regression"))
    assert not handler.context.healing_client.events
    assert denied.actions == 0 and handler.healer_calls == 0 and handler.original_failure == "text_mismatch"


def test_on_without_a_client_does_not_run_and_success_does_not_heal(tmp_path, monkeypatch):
    handler, calls = _replay(tmp_path)
    _enabled(monkeypatch)
    blocked = handler.handle(_claim(purpose="regression"))
    assert blocked.actions == 0 and blocked.outcome == "error" and handler.stopped_reason == "healing_runtime_unavailable"
    handler, calls = _replay(tmp_path)
    _enabled(monkeypatch)
    handler.context.healing_client = Client(0)
    result = handler.handle(_claim(purpose="regression"))
    assert result.outcome == "completed" and result.actions == len(calls) == 1
    assert handler.healer_calls == 0


@pytest.mark.parametrize("reason", ["ambiguous", "loading_timeout", "product_violation", "unknown", "check_failed"])
def test_failure_class_blocks_before_reservation(tmp_path, monkeypatch, reason):
    handler, _ = _replay(tmp_path)
    _enabled(monkeypatch)
    client = handler.context.healing_client = Client()
    def fail(**kwargs):
        raise MobileAgentRejected(reason)
    monkeypatch.setattr(handler.adapter, "replay_step", fail)
    assert handler.handle(_claim(purpose="regression")).actions == 0
    assert not handler._accept_locator_recovery("a", "layout_shift", _screen(handler.context.before))
    assert not client.events


@pytest.mark.parametrize("failure", ["denied", "over_calls", "over_seconds", "old", "expired", "trial", "off"])
def test_unusable_episode_never_reaches_model(tmp_path, monkeypatch, failure):
    handler, _ = _replay(tmp_path)
    if failure != "off":
        _enabled(monkeypatch)
    client = handler.context.healing_client = Client()
    claim = _claim(purpose="trial" if failure == "trial" else "regression")
    if failure == "denied":
        client.calls = 0
    if failure == "over_calls":
        client.calls = 2
    if failure == "over_seconds":
        client.seconds = 6
    if failure == "old":
        client.replayed = True
    if failure == "expired":
        now = [0.0]
        handler.context.readiness_clock = lambda: now[0]
        original = client.reserve
        def reserve(**kwargs):
            now[0] += 6
            return original(**kwargs)
        client.reserve = reserve
    def fail(**kwargs):
        assert not handler._accept_locator_recovery("a", "layout_shift", _screen(handler.context.before))
        raise MobileAgentRejected("layout_shift")
    monkeypatch.setattr(handler.adapter, "replay_step", fail)
    assert handler.handle(claim).actions == 0
    assert not handler._accept_locator_recovery("b", "layout_shift", _screen(handler.context.before))
    assert client.events == ([] if failure in {"off", "trial"} else ["reserve"])


def test_unproven_target_still_consumes_only_episode(tmp_path, monkeypatch):
    handler, _ = _replay(tmp_path)
    _enabled(monkeypatch)
    client = handler.context.healing_client = Client()
    def fail(**kwargs):
        assert not handler._accept_locator_recovery("a", "layout_shift", handler.context.before)
        raise MobileAgentRejected("layout_shift")
    monkeypatch.setattr(handler.adapter, "replay_step", fail)
    assert handler.handle(_claim(purpose="regression")).actions == 0
    assert not handler._accept_locator_recovery("b", "layout_shift", _screen(handler.context.before))
    assert client.events == ["reserve", "proposal"] and handler.healer_calls == 1
