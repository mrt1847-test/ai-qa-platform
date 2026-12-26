"""Submit a candidate APK, gate smoke and fetch optional advisory results from any trusted CI."""
import argparse
from hashlib import file_digest, sha256
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from uuid import UUID


def check_result(mode, body, run, commit, external, digest, *, generic=False):
    identity = body["ci_run_id"] if generic else body["github_run_id"]
    if (generic and body.get("github_run_id") is not None or
            (body["run_id"],body["commit_sha"],identity,body["apk_sha256"]) != (run,commit,external,digest)):
        raise ValueError("run identity mismatch")
    status = body["status"]
    if mode == "smoke" and "advisory" not in body:
        if status == "passed" and body["deployable"] is True:
            return 0
        if body.get("deployable") is False:
            if status in ("failed","timed_out"):
                return 1
            if status in ("queued","running"):
                return None
    if mode == "feature" and body.get("advisory") is True and "deployable" not in body:
        if status in ("planning","running"):
            return None
        if status in ("finished","error","timed_out"):
            return 0
    raise ValueError("unexpected result")


def request(origin, path, data=None, **headers):
    url = urlsplit(origin)
    if url.scheme != "https" or url.username or url.password or url.path or url.query or url.fragment:
        raise ValueError("invalid origin")
    connection = HTTPSConnection(url.hostname,url.port,timeout=180)
    try:
        connection.request("GET" if data is None else "POST",path,body=data,
                           headers={"Authorization":"Bearer "+os.environ["AIQA_CI_TOKEN"],**headers})
        response = connection.getresponse()
        if response.status != (200 if data is None else 202):
            print(f"AI QA HTTP {response.status}", file=sys.stderr)
            raise ValueError("request rejected")
        return json.loads(response.read())
    finally:
        connection.close()


def summary(body, origin):
    lines = [f"### AI QA · {body['status']}"]
    if body.get("advisory"):
        counts = body["coverage"]
        verdicts = [row["verdict"] for row in body["cases"]]
        lines += [f"참고용 · 요구사항 판정 {int(counts['evaluated'])}/{int(counts['total'])}",
                  f"통과 {verdicts.count('PASS')} · 결함 의심 {verdicts.count('FAIL')} · 미판정 {verdicts.count('INCONCLUSIVE')}"]
    url = body["result_url"]
    if url.startswith(origin+"/ui/projects/") and re.fullmatch(r"[a-zA-Z0-9:/?=._-]+",url):
        lines.append(f"[AI QA 결과 보기]({url})")
    text = "\n\n".join(lines)+"\n"
    print(text)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf8") as file:
            file.write(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("submit","smoke","feature"))
    parser.add_argument("--apk",type=Path)
    parser.add_argument("--requirements",type=Path)
    args = parser.parse_args()
    env = os.environ
    origin = env["AIQA_ORIGIN"].rstrip("/")
    generic = "AIQA_CI_RUN_ID" in env
    external = env["AIQA_CI_RUN_ID" if generic else "GITHUB_RUN_ID"]
    commit = env["AIQA_COMMIT_SHA"].lower()
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}" if generic else r"[1-9][0-9]{0,19}", external):
        raise ValueError("invalid CI run ID")
    base = "/api/v1/ci/runs"
    if args.mode=="submit":
        with args.apk.open("rb") as file:
            digest=file_digest(file,"sha256").hexdigest()
            file.seek(0)
            key = ("ci-"+sha256((external+":"+commit).encode()).hexdigest() if generic
                   else "smoke-"+external+"-"+commit)
            header = "X-CI-Run-ID" if generic else "X-GitHub-Run-ID"
            response=request(origin,base,file, **{"X-Commit-SHA":commit,"X-APK-SHA256":digest,
                header:external,"Content-Type":"application/vnd.android.package-archive",
                "Idempotency-Key":key,"Content-Length":str(os.fstat(file.fileno()).st_size)})
        run=str(UUID(response["run_id"]))
        if env.get("GITHUB_OUTPUT"):
            with open(env["GITHUB_OUTPUT"],"a",encoding="utf8") as out:
                out.write(f"run_id={run}\napk_sha256={digest}\n")
        else:
            print(json.dumps(dict(run_id=run, apk_sha256=digest)))
        return 0
    run = str(UUID(env["AIQA_RUN_ID"]))
    digest = env["AIQA_APK_SHA256"]
    path = base+"/"+run
    if args.mode=="feature":
        path += "/feature-tests"
        if args.requirements.is_symlink() or not args.requirements.is_file() or args.requirements.stat().st_size>16000:
            raise ValueError("invalid document")
        data = dict(pr_number=int(env["PR_NUMBER"]),title=env["PR_TITLE"],
                    requirements=args.requirements.read_text(encoding="utf-8-sig"))
        request(origin,path,json.dumps(data,ensure_ascii=False).encode(),
                **{"Content-Type":"application/json","Idempotency-Key":"pr-"+run})
    end = time.monotonic()+int(env.get("AIQA_WAIT_SECONDS","3900"))
    while time.monotonic()<end:
        result=request(origin,path)
        code=check_result(args.mode,result,run,commit,external,digest,generic=generic)
        if code is not None:
            summary(result,origin)
            return code
        time.sleep(10)
    raise TimeoutError("check incomplete")


if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,TypeError,HTTPException,AttributeError):
        print("AI QA 검사를 완료할 수 없습니다. 설정과 실행 상태를 확인하세요.",file=sys.stderr)
        sys.exit(2)
