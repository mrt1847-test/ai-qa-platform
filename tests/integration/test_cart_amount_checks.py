from types import SimpleNamespace
import pytest
from aiqa.domain.check_expressions import verdict, cart_facts, check_tree

IDS = ['detail','unit','quantity','total']
TREE = {'version': 1, 'operands': IDS, 'root': {'op': 'CART_KRW', 'args': IDS}}


def evaluate(values, *, status='satisfied', sku='A'):
    targets = [(key,key) for key in IDS]
    scopes = [(key,SimpleNamespace(identity=sku if key=='unit' else 'A',
               field='quantity' if key=='quantity' else 'price')) for key in IDS]
    binding = SimpleNamespace(targets=targets, product_scopes=scopes)
    checks = {key: ({'kind':'text','expected':value}, 'step' if key=='detail' else 'final',
                     'detail-screen' if key=='detail' else None) for key,value in zip(IDS,values)}
    facts = cart_facts(binding, checks, dict.fromkeys(IDS,'exact_text_match'))
    return verdict(TREE, {**dict.fromkeys(IDS,'satisfied'), 'unit':status}, facts)


@pytest.mark.parametrize('values,expected', [
    (['1,500원','₩1500','2','3,000원'],'PASS'),
    (['0원','₩0','2','0원'],'PASS'),
    (['1,500원','₩1600','2','3,200원'],'FAIL'),
    (['1,500원','₩1500','2','2,999원'],'FAIL'),
    (['1,500원','₩1500','1','1,500원'],'FAIL'),
    (['1,500원','₩1500','2','3000.1원'],'FAIL'),
    (['1,500원','USD 1500','2','3000원'],'INCONCLUSIVE'),
    (['1,500원','1500','2','3000원'],'INCONCLUSIVE'),
])
def test_cart(values, expected):
    assert evaluate(values) == expected


def test_missing_or_different_sku_never_passes():
    values = ['1,500원','₩1500','2','3,000원']
    assert evaluate(values, sku='B') == 'INCONCLUSIVE'
    assert evaluate(values, status='not_run') == 'INCONCLUSIVE'
    with pytest.raises(ValueError):
        check_tree(dict(TREE,root={'op':'CART_KRW','args':['unit']*4}), IDS)
