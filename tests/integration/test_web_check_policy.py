"""Exercise the Web worker's approved check policy with local post-action captures."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from aiqa.contracts.checks import CheckSpec
from aiqa.contracts.models import OwnedCheck, RoleBinding
from aiqa.models.broker import ModelBroker, ModelTransport
from aiqa.worker.web_jobs import WebReplayHandler, fixture_web_observation


class Replies(ModelTransport):
    calls = 0

    def complete(self, check_id):
        self.calls += 1
        return '{"status":"unknown","reason":"uncertain"}'


def verify(dom, *, subject='#price', method='deterministic_then_ai_unknown',
           supplement=False, connect=True, reread=None):
    transport = Replies()
    frame = replace(fixture_web_observation(), dom=dom)
    broker = ModelBroker('item', (RoleBinding('verification', 1, 'fixture', 'ref'),),
                         (OwnedCheck('price', 'item'),), ())
    context = SimpleNamespace(
        checks=(CheckSpec('price', 'text', '500', subject, method=method,
                          allow_unknown_supplement=supplement),),
        verify_broker=broker if connect else None, verify_transport=transport if connect else None,
        verify_control=None, heal_budget_remaining=0, approved_failure_reason=None,
        healable_check_id=None, approved=SimpleNamespace(digest='pin'), healing_context=None,
        heal_observation=None, worker_model_call=None, cancelled=False,
        observe=None if reread is None else lambda: replace(frame, observation_id='read-2', dom=reread))
    outcome = WebReplayHandler._verify_and_heal(SimpleNamespace(context=context), frame, healing_enabled=False)
    return outcome.check_results[0].status, transport.calls


@pytest.mark.parametrize('dom,status', [
    ('<div id="price">500</div>', 'satisfied'),
    ('<div id="price">600</div>', 'violated'),
    ('<div id="price">500</div><div id="price">600</div>', 'unknown'),
    ('<div id="price">500', 'unknown'),
    ('<div hidden id="price">500</div>', 'unknown'),
    ('<div aria-busy="true"><span id="price">500</span></div>', 'unknown'),
    ('{"nodes":[{"locator":"#price","text":"500"},{"locator":"#price","text":"600"}]}', 'unknown'),
    ('{"nodes":[{"locator":"#price","text":"500"}],"complete":false}', 'unknown'),
])
def test_only_unique_complete_web_observations_decide(dom, status):
    assert verify(dom) == (status, 0)


def test_monitoring_an_approved_scope_distinguishes_absence_from_lookup_failure():
    dom = '<div id="item"><span>Product</span></div>'
    assert verify(dom, subject='#item #price', reread=dom) == ('violated', 0)
    assert verify(dom, subject='#item #price', reread='<div></div>') == ('unknown', 0)
    assert verify(dom, subject='#other #price', reread=dom) == ('unknown', 0)
    assert verify(dom, reread=dom) == ('unknown', 0)


def test_web_check_policy_never_supplements_a_conclusive_result():
    match = '<span id="price">500</span>'
    assert verify(match, method='deterministic', connect=False) == ('satisfied', 0)
    assert verify(match, supplement=True) == ('satisfied', 0)
    assert verify(match.replace('500', '600'), supplement=True) == ('violated', 0)
    assert verify('<div></div>', supplement=True) == ('unknown', 1)
    assert verify(match, method='ai_visual') == ('unknown', 1)
