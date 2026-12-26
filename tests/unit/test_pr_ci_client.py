import pytest
from tools.ci_pr import check_result


def test_only_bound_smoke_can_pass():
    body = dict(run_id="run",commit_sha="abc",github_run_id="17",apk_sha256="xyz",
                status="passed",deployable=True)
    assert check_result("smoke", body, "run","abc","17","xyz") == 0
    for key in ("run_id","commit_sha","github_run_id","apk_sha256","status","deployable"):
        with pytest.raises(ValueError):
            check_result("smoke", {**body,key:"different"}, "run","abc","17","xyz")
    assert check_result("smoke", {**body,"status":"failed","deployable":False}, "run","abc","17","xyz")==1


def test_advisory_does_not_gate_or_report_an_unverified_pass():
    body=dict(run_id="run",commit_sha="abc",github_run_id="17",apk_sha256="xyz",advisory=True,
              status="finished",cases=[dict(verdict="FAIL")],coverage={"total":2,"evaluated":1})
    assert check_result("feature",body,"run","abc","17","xyz")==0
    assert check_result("feature",dict(body,status="running"),"run","abc","17","xyz") is None
    with pytest.raises(ValueError):
        check_result("smoke",body,"run","abc","17","xyz")
