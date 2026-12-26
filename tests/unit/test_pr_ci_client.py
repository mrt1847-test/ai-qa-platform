import pytest
from tools.ci_pr import check_result


def test_generic_client_submits_and_polls_without_github(tmp_path, monkeypatch, capsys):
    import hashlib
    import json
    import sys
    from uuid import uuid4
    from tools import ci_pr
    run, commit, external = str(uuid4()), "b"*40, "jenkins.42"
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"candidate")
    digest = hashlib.sha256(b"candidate").hexdigest()
    for key in ("GITHUB_RUN_ID", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(key, raising=False)
    for name, value in dict(ORIGIN="https://qa.example", COMMIT_SHA=commit, CI_RUN_ID=external).items():
        monkeypatch.setenv("AIQA_"+name, value)
    def service(origin, path, data=None, **headers):
        if data is not None:
            assert headers["X-CI-Run-ID"] == external and "X-GitHub-Run-ID" not in headers
            assert headers["X-APK-SHA256"] == digest and data.read() == b"candidate"
            return dict(run_id=run)
        assert path == "/api/v1/ci/runs/"+run
        return dict(run_id=run, ci_run_id=external, github_run_id=None, commit_sha=commit,
                    apk_sha256=digest, status="passed", deployable=True, result_url=origin+"/ui/projects/1")
    monkeypatch.setattr(ci_pr, "request", service)
    monkeypatch.setattr(sys, "argv", ["ci_pr", "submit", "--apk", str(apk)])
    assert ci_pr.main() == 0
    assert json.loads(capsys.readouterr().out) == dict(run_id=run, apk_sha256=digest)
    monkeypatch.setenv("AIQA_RUN_ID", run)
    monkeypatch.setenv("AIQA_APK_SHA256", digest)
    monkeypatch.setattr(sys, "argv", ["ci_pr", "smoke"])
    assert ci_pr.main() == 0
    monkeypatch.setenv("AIQA_CI_RUN_ID", "jenkins.43")
    with pytest.raises(ValueError):
        ci_pr.main()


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
