from tools.regression_inventory import compare, baseline, key


def test_inventory_preserves_phases_and_deduplicates_without_parameter_values():
    node = 'tests/test_a.py::test_input[private-input]'
    old = baseline(f'- FAILED `{node}`\n- ERROR `{node} setup`\n- ERROR `{node} teardown`')
    assert len(old) == 3
    current = [(key(node, phase), 'failed') for phase in ('setup', 'teardown', 'setup')]
    current.append((key('tests/test_a.py::test_input[other]', 'call'), 'failed'))
    results = compare(old, current)
    assert list(results.values()).count('persistent') == 2
    assert list(results.values()).count('new') == 1
    assert results[key(node, 'call')] == 'not_run'
    assert 'private-input' not in str(results)


def test_inventory_distinguishes_missing_skipped_and_passed():
    node = 'tests/test_x.py::test_a'
    old = {key(node, 'call')}
    for state in ('passed', 'skipped'):
        assert compare(old, [(key(node, 'call'), state)]) == dict.fromkeys(old, state)
    assert compare(old, []) == dict.fromkeys(old, 'missing')
