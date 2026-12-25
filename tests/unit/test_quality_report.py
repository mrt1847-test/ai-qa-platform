import pytest

from tools.quality_report import report, markdown


def sample(i):
    return dict(sample_id=str(i), case_version='v1', label='FAIL', group_id=str(i), split='eval')


def result(i, status='FAIL', repeat=1):
    return dict(sample_id=str(i), case_version='v1', status=status, repeat=repeat,
                reason='loading' if status == 'INCONCLUSIVE' else None)


def test_defect_denominator_includes_unknowns():
    rows = [result(i) for i in range(7)] + [result(7, 'PASS'), result(8, 'INCONCLUSIVE'),
                                           result(9, 'INCONCLUSIVE')]
    stats = report([sample(i) for i in range(10)], rows)['v1']
    assert stats['false_pass'] == .1 and stats['detection'] == .7
    assert stats['FAIL']['unknown'] == .2 and stats['FAIL']['coverage'] == .8
    assert stats['reasons'] == {'loading': 2} and stats['false_fail'] is None
    assert stats['FAIL']['coverage_ci95'][0] < .8 < stats['FAIL']['coverage_ci95'][1]


def test_repeats_do_not_inflate_denominator_and_missing_is_explicit():
    samples = [sample(1), dict(sample(2), label='PASS')]
    rows = [result(1, 'INCONCLUSIVE', i) for i in range(1, 21)]
    stats = report(samples, rows)['v1']
    assert stats['FAIL']['total'] == 1 and stats['PASS']['missing'] == 1
    assert stats['consistency'] == 1 and stats['all_unknown'] == 1
    assert stats['FAIL']['coverage'] == 0 and stats['missing_ids'] == ['2']
    assert 'loading' in markdown({'v1': stats})
    rows[-1]['status'] = 'PASS'
    assert report(samples, rows)['v1']['consistency'] == 0


def test_tuning_samples_and_unrun_first_observations_do_not_count_as_pass():
    samples = [sample(1), dict(sample(2), split='tune')]
    stats = report(samples, [result(1, 'PASS', 2)])['v1']
    assert stats['FAIL']['missing'] == 1 and stats['FAIL']['total'] == 1
    assert stats['false_pass'] is None and stats['consistency'] is None


def test_related_variants_are_not_independent_trials():
    stats = report([sample(1), dict(sample(2), group_id='1')], [result(1), result(2)])['v1']
    assert stats['FAIL']['independent_groups'] == 1
    assert stats['FAIL']['coverage_ci95'] is None


@pytest.mark.parametrize('bad', [[result(1), result(1)], [result(2)], [result(1, 'INVALID')],
                                 [dict(result(1), case_version='old')]])
def test_invalid_results_rejected(bad):
    with pytest.raises(ValueError):
        report([sample(1)], bad)
