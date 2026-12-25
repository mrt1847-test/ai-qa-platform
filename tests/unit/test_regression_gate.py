from tools.check_regression import violations


def test_empty_incomplete_and_failed_inventories_cannot_pass():
    old = {('case', 'call')}
    ok = [['case', phase, 'passed', ''] for phase in ('setup', 'call', 'teardown')]
    def gate(rows, count=1, status=0):
        return violations(dict(collected=count, exitstatus=status, reports=rows), old, set(), 'required')

    assert not gate(ok)
    assert gate([], 0)
    assert gate(ok, status=1)
    assert gate(ok[:-1])
    assert gate([['new', 'call', 'failed', '']])
    assert gate([['case', 'setup', 'skipped', '']])
    assert gate([['other', phase, result, site] for _, phase, result, site in ok])
    assert gate(ok + [['broken', 'collect', 'failed', '']])


def test_only_the_explicit_postgres_group_may_be_deferred_to_another_job():
    old = {('case', 'call')}
    rows = [['case', phase, 'passed', ''] for phase in ('setup', 'call', 'teardown')]
    remote = [['db', phase, 'passed', ''] for phase in ('setup', 'call', 'teardown')]
    deferred = [['db', 'setup', 'skipped', ''], ['db', 'teardown', 'passed', '']]
    data = dict(collected=2, exitstatus=0, reports=rows + deferred)
    assert not violations(data, old, {'db'}, 'required')
    assert violations(data, old, {'db'}, 'postgres')
    assert violations(dict(data, reports=deferred, collected=1), old, {'db'}, 'postgres')
    assert not violations(dict(data, reports=remote, collected=1), old, {'db'}, 'postgres')
