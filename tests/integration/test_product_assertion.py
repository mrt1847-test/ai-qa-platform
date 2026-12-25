"""Scoped product assertions through the worker and the server's required ITEM aggregate."""
import copy
import json
from dataclasses import asdict, replace
from types import SimpleNamespace

import pytest

from aiqa.contracts.cases import CheckSpec
from aiqa.environments.android_hierarchy import parse_android_hierarchy
from aiqa.recording.check_bindings import BindingRejected, validate_bindings
from aiqa.worker.bound_check_evaluation import evaluate_bound_checks
from aiqa.worker.case_context import CaseTarget, WorkerCaseContext
from test_replay_check_results import STAMP, recorded, replay, ux_app

PACKAGE = 'com.shop.app'
PREFIX = PACKAGE + ':id/'
SCOPE = dict(container_id=PREFIX+'card', identity_id=PREFIX+'sku', identity='A', ready_id=PREFIX+'status')
CHECKS = [('name', 'Blue mug'), ('price', '12000'), ('image', 'loaded')]


def binding(scope=SCOPE):
    rows = [dict(check_id=k, resource_id=PREFIX+k, product={**scope, 'field': k}) for k, _ in CHECKS]
    raw = dict(step_boundaries=[], check_targets=rows)
    definition = dict(final_expected=[dict(id=k, kind='text', expected=v) for k,v in CHECKS])
    doc = validate_bindings(raw, definition=definition,
        settings=dict(target_kind='android', android_package=PACKAGE), action_ids=['a'])
    assert doc.to_document() == raw
    return doc


def node(field, text, children=''):
    return (f'<node package="{PACKAGE}" password="false" visible-to-user="true" '
            f'resource-id="{PREFIX}{field}" text="{text}">{children}</node>')


def card(sku, state='ready', price='12000', image='loaded'):
    fields = node('sku', sku) + node('status', state) + node('name', 'Blue mug')
    if price: fields += node('price', price)
    return node('card', '', fields + node('image', image))


@pytest.mark.parametrize('scenario,expected', [
    ('normal','PASS'), ('missing','FAIL'), ('broken','FAIL'), ('wrong','FAIL'),
    ('loading','PASS'), ('popup','INCONCLUSIVE'), ('reordered','PASS'),
    ('duplicate','INCONCLUSIVE'), ('unconfirmed_image','INCONCLUSIVE'),
    ('permanent_loading','INCONCLUSIVE'), ('missing_card','INCONCLUSIVE')])
def test_product_verdict_uses_one_approved_card(replay, monkeypatch, scenario, expected):
    import aiqa.store.replay_check_results as results
    doc = binding()
    finish = replay['finish']
    reads, ticks = [], [0.0]

    def observe(**kwargs):
        reads.append(1)
        state = 'ready'
        if scenario == 'popup': state = 'occluded'
        if scenario == 'permanent_loading' or scenario == 'loading' and len(reads) == 1: state = 'loading'
        price = {'missing':'', 'wrong':'9000'}.get(scenario, '12000')
        image = {'broken':'error', 'unconfirmed_image':''}.get(scenario, 'loaded')
        a = card('A', state, price, image)
        b = card('B')
        cards = {'reordered': b+a, 'duplicate': a+a, 'missing_card': b}.get(scenario, a+b)
        xml = ('<hierarchy rotation="0">'+cards+'</hierarchy>').encode()
        snapshot = parse_android_hierarchy(xml, package=PACKAGE, resource_ids=kwargs['resource_ids'],
                                            rotation=0, product_scopes=kwargs['product_scopes'])
        return SimpleNamespace(snapshot=snapshot, captured_at=STAMP)

    with replay['r']['store'].transaction() as c:
        source = results.load_replay_check_source(c, finish)
        context = copy.deepcopy(source.context)
        checks = tuple(CheckSpec(k,'text',v) for k,v in CHECKS)
        context.update(steps=[], final_expected=[asdict(check) for check in checks])
        source = replace(source, context=context, binding=doc)
        monkeypatch.setattr(results, 'load_replay_check_source', lambda *_: source)
        pin = WorkerCaseContext(context['case_version_id'],context['content_hash'],'goal',
            CaseTarget('android',PACKAGE),(),checks,context['context_hash'],json.dumps(context))
        n = len(source.native.steps)
        rows = evaluate_bound_checks(pin, doc, source.native, action_index=n, total_actions=n,
            observed_at=STAMP, checkpoint=lambda:True, timeout=1, hierarchy_observer=observe,
            clock=lambda:ticks[0], pause=lambda delta:ticks.__setitem__(0,ticks[0]+delta),
            visual=lambda *_:pytest.fail('unexpected model call'))
        batch = tuple({**asdict(row), 'action_id':'runtime-5'} for row in rows)
        assert results.persist_replay_check_results(c, replace(finish, check_results=batch)) == expected
        if scenario in {'missing', 'loading'}:
            assert len(reads) == 2


def test_binding_rejects_foreign_scope():
    with pytest.raises(BindingRejected):
        binding({**SCOPE, 'container_id':'other.app:id/card'})
