from itertools import product
from dataclasses import replace
import pytest

from aiqa.domain.check_expressions import check_tree, verdict
from aiqa.contracts.cases import CaseDefinition, CheckSpec, PathPolicy
from aiqa.domain.versions import verification_digest, _content_document


def expr(op, args, operands=('a', 'b')):
    return {'version': 1, 'operands': list(operands), 'root': {'op': op, 'args': args}}


@pytest.mark.parametrize('x,y', product(['violated', 'unknown', 'satisfied'], repeat=2))
def test_truth_and_independent_checks(x, y):
    statuses = {'a': x, 'b': y}
    order = ['violated', 'unknown', 'satisfied']
    labels = ['FAIL', 'INCONCLUSIVE', 'PASS']
    for op, fn in [('AND', min), ('OR', max)]:
        tree = expr(op, ['a','b'])
        assert verdict(tree, statuses) == labels[fn(order.index(x), order.index(y))]
        assert verdict(tree, dict(statuses, other='violated')) == 'FAIL'
    assert verdict(expr('NOT', ['a'], ['a']), {'a': x}) == labels[2-order.index(x)]


def test_expression_rejects_invalid_and_legacy_hash_is_stable():
    cycle = expr('NOT', [], ['a'])
    cycle['root']['args'].append(cycle['root'])
    for tree in [cycle, expr('OR', []), expr('NOT', ['a','b']), expr('OR',['a','z']),
                 expr('OTHER',['a','b']), expr('AND',['a','a']), expr('AND',['a','b'],['a']),
                 dict(expr('OR',['a','b']),version=True)]:
        with pytest.raises(ValueError):
            check_tree(tree, ['a','b'])
    definition = CaseDefinition('', 'shop', (), {}, {}, (),
        tuple(CheckSpec(key,'text','yes') for key in ('a','b')), PathPolicy())
    assert 'check_expression' not in _content_document(definition)
    saved = replace(definition, check_expression=expr('OR',['a','b']))
    assert verification_digest(saved) != verification_digest(definition)
    from aiqa.api.cases import _definition
    assert _definition(_content_document(saved)) == saved
    with pytest.raises(ValueError):
        _content_document(replace(saved, final_expected=()))
    assert verdict(None, {'a':'not_run'}) == 'INCONCLUSIVE'
    assert verdict(None, {'a':'violated', 'b':'satisfied'}) == 'FAIL'


def test_not_requires_structural_proof_of_mismatch_in_product_evaluation():
    tree = expr('NOT',['a'],['a'])
    for reason in ('required_product_field_absent','ai_visual_violated',''):
        assert verdict(tree,{'a':'violated'}, reasons={'a': reason}) == 'INCONCLUSIVE'
    assert verdict(tree,{'a':'violated'},reasons={'a':'state_mismatch'}) == 'PASS'
