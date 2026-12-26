from tools.check_regression import violations


def test_smoke_manifest_must_match_every_executed_case_including_parameters(tmp_path, monkeypatch):
    import json
    import sys
    import pytest
    from tools import check_regression, regression_inventory
    selected = tmp_path / "smoke.txt"
    selected.write_text("test_case[missing]\n", encoding="utf8")
    inventory = tmp_path / "smoke.json"
    monkeypatch.setattr(check_regression, "SMOKE", selected, raising=False)
    monkeypatch.setattr(sys, "argv", ["gate", "smoke", str(inventory)])
    rows = [[*regression_inventory.key("test_case[missing]", phase), "passed", ""]
            for phase in ("setup", "call", "teardown")]
    def run(events):
        inventory.write_text(json.dumps(dict(collected=1, exitstatus=0, reports=events)), encoding="utf8")
        with pytest.raises(SystemExit) as outcome:
            check_regression.main()
        return outcome.value.code
    assert run(rows) == 0
    assert run([[rows[0][0],"setup","skipped",""], rows[2]]) == 1
    selected.write_text("test_case[missing]\nother\n", encoding="utf8")
    assert run(rows) == 1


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
