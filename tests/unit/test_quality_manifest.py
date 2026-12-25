import copy
import json
from pathlib import Path

import pytest

from tools.quality_report import load_manifest, validate

ROOT = Path(__file__).parents[1] / 'fixtures' / 'quality'


def test_reference_observations_include_loading_and_actual_defects():
    samples = load_manifest(ROOT / 'manifest.json')
    assert {s['sample_id']: s['label'] for s in samples} == {
        'normal': 'PASS', 'missing': 'FAIL', 'broken': 'FAIL', 'wrong': 'FAIL',
        'loading': 'PASS', 'popup': 'INCONCLUSIVE'}
    loading = next(s for s in samples if s['sample_id'] == 'loading')
    assert [o['decision'] for o in loading['observations']] == ['WAIT', 'PASS']
    prior = json.loads((ROOT / 'before.json').read_text(encoding='utf-8'))
    assert prior['revision'] == '01607e5' and prior['status'] == 'satisfied'


@pytest.mark.parametrize('mutation', ['split', 'duplicate', 'hash', 'order', 'regroup', 'region'])
def test_manifest_rejects_contamination_and_corruption(mutation):
    rows = copy.deepcopy(load_manifest(ROOT / 'manifest.json'))
    if mutation == 'split':
        rows[1]['split'] = 'tune'
    elif mutation == 'duplicate':
        rows.append(rows[0])
    elif mutation == 'hash':
        rows[0]['observations'][0]['frame_hash'] = '0' * 64
    elif mutation == 'order':
        rows[4]['observations'].reverse()
    elif mutation == 'regroup':
        rows[4].update(group_id='clone', split='tune')
    else:
        rows[0]['region'][2] = 2000
    with pytest.raises(ValueError):
        validate(rows, ROOT)
