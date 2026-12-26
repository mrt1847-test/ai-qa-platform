"""Bearer-only CI ingress. The HTTP body is a single raw APK."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPBearer
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aiqa.api.ci_contracts import AdvisoryReport, CiError, FeatureAccepted, RunAccepted, SmokeReport
from aiqa.domain.ci_access import CiRejected, authenticate
from aiqa.domain.ci_runs import admit, check_device, prior_run, refresh_runs, suite_size
from aiqa.domain.executions import ExecutionRejected
from aiqa.domain.hashing import canonical_hash
from aiqa.environments.app_builds import ApkInspectionSpec, ApkRejected, register_app_build_staged
from aiqa.store.artifacts import APK_BYTE_LIMIT, ArtifactRejected
from aiqa.store.database import migrate_store


def _scope(request):
    values = request.headers.getlist("authorization")
    match = re.fullmatch(r"Bearer ([A-Za-z0-9._~+/=-]{32,512})", values[0]) if len(values) == 1 else None
    if not match:
        raise CiRejected("unauthorized", 401)
    return authenticate(match[1])


def _header(request, name, pattern):
    values = request.headers.getlist(name)
    if len(values) != 1 or not re.fullmatch(pattern, values[0]):
        raise CiRejected("invalid_" + name.lower().replace("-", "_"))
    return values[0]


def _external_id(request):
    if "X-CI-Run-ID" in request.headers:
        if "X-GitHub-Run-ID" in request.headers:
            raise CiRejected("ambiguous_ci_run_id")
        return "ci:" + _header(request, "X-CI-Run-ID", r"[a-zA-Z0-9_.:-]{1,80}")
    return _header(request, "X-GitHub-Run-ID", r"[1-9][0-9]{0,19}")


def _submit(app, scope, key, digest, commit, external, apk):
    # Retain the original canonical key for retries of previously accepted GitHub requests.
    fingerprint = canonical_hash(dict(apk=digest, commit=commit, github=external), "canon-json-v1")
    store = app.state.open_store()
    try:
        migrate_store(store)
        with store.transaction() as c:
            existing = prior_run(c, scope, key, fingerprint)
            if existing:
                return existing
            now = datetime.now(timezone.utc)
            refresh_runs(c, now)
            check_device(c, scope, now)
            _, package = suite_size(c, scope)

        def validate(view):
            if (not view.ready or not view.signer_sha256 or view.package_name != package
                    or scope.signer and scope.signer != view.signer_sha256):
                raise CiRejected("apk_not_verified")

        spec = ApkInspectionSpec(scope.project, commit + ".apk", apk, len(apk),
                                 registered_by=str(scope.actor.actor_id))
        _, build = register_app_build_staged(store, spec, tool_path=getattr(app.state, "apk_metadata_tool", ...), validate=validate)
        if build.content_hash != "sha256:" + digest:
            raise CiRejected("apk_hash_mismatch")
        with store.transaction() as c:
            return admit(c, scope, key, fingerprint, commit, external, build)
    finally:
        store.close()


def _read(app, scope, run):
    from aiqa.domain.ci_results import report
    store = app.state.open_store()
    try:
        migrate_store(store)
        with store.transaction() as c:
            if not c.execute("SELECT 1 FROM ci_runs WHERE scope_hash=? AND run_id=?", (scope.key, run)).fetchone():
                raise CiRejected("not_found", 404)
            refresh_runs(c, datetime.now(timezone.utc))
        with store.read_transaction() as c:
            return report(c, store.config.artifacts_dir, scope, run, app.state.settings.public_origin or "")
    finally:
        store.close()


def _response(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store",
        **({"WWW-Authenticate": "Bearer"} if status == 401 else {})})


def install_ci(app):
    bearer = HTTPBearer(scheme_name="CI", auto_error=False, description="Dedicated CI token for a server-pinned Android suite and device.")
    headers = {
        "Idempotency-Key": "Stable request ID. Reuse for retries of the same APK, commit and CI run.",
        "X-APK-SHA256": "SHA-256 of the raw APK, 64 hex characters.",
        "X-Commit-SHA": "Full Git commit SHA, 40 or 64 hex characters.",
        "X-CI-Run-ID": "External pipeline ID, 1-80 ASCII letters, digits or ._:-. Supply exactly one run ID header.",
        "X-GitHub-Run-ID": "Legacy positive decimal GitHub Actions run ID. Omit when using X-CI-Run-ID.",
    }
    binary = {"schema": {"type": "string", "format": "binary"}}

    errors = {status: {"model": CiError, "description": message} for status, message in {
        401: "Invalid CI credential", 403: "Feature permission denied", 404: "Run not found in scope",
        409: "Idempotency conflict or device busy", 413: "Payload too large", 415: "Unsupported media type",
        422: "Invalid request, APK or approved suite", 503: "CI configuration or worker unavailable"
    }.items()}
    @app.post("/api/v1/ci/runs", status_code=202, tags=["CI"], dependencies=[Depends(bearer)],
              response_model=RunAccepted, responses=errors,
              openapi_extra={
                  "parameters": [{"name": name, "in": "header", "required": not name.endswith("-Run-ID"), "description": info,
                                  "schema": {"type": "string"}} for name, info in headers.items()],
                  "requestBody": {"required": True, "content": {
                      "application/vnd.android.package-archive": binary, "application/octet-stream": binary}},
              })
    async def submit(request: Request):
        """Submit one signed APK. Returns run_id for polling. Each case clears the target app's data."""
        try:
            scope = _scope(request)
            key = _header(request, "Idempotency-Key", r"[a-zA-Z0-9_.:-]{1,128}")
            digest = _header(request, "X-APK-SHA256", r"[a-fA-F0-9]{64}").lower()
            commit = _header(request, "X-Commit-SHA", r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?").lower()
            external = _external_id(request)
            if request.query_params or request.headers.get("content-type", "").split(";")[0] not in (
                    "application/vnd.android.package-archive", "application/octet-stream"):
                raise CiRejected("expected_raw_apk", 415)
            blob, hasher = bytearray(), hashlib.sha256()
            async for chunk in request.stream():
                if len(blob) + len(chunk) > APK_BYTE_LIMIT:
                    raise CiRejected("apk_too_large", 413)
                blob.extend(chunk)
                hasher.update(chunk)
            if not blob or hasher.hexdigest() != digest:
                raise CiRejected("apk_hash_mismatch")
            apk = bytes(blob)
            del blob
            run = await run_in_threadpool(_submit, app, scope, key, digest, commit, external, apk)
            return _response({"run_id": run}, 202)
        except CiRejected as exc:
            return _response({"error": exc.code}, exc.status)
        except (ApkRejected, ArtifactRejected, ExecutionRejected):
            return _response({"error": "apk_or_suite_invalid"}, 422)

    @app.get("/api/v1/ci/runs/{run_id}", tags=["CI"], dependencies=[Depends(bearer)],
             response_model=SmokeReport, responses=errors)
    def read(run_id: str, request: Request):
        """Poll queued/running until passed, failed or timed_out. Only deployable=true permits release.

        Assertion screenshots and result URLs require project access in the AI QA web application.
        """
        try:
            scope = _scope(request)
            try:
                run = str(UUID(run_id))
            except ValueError:
                raise CiRejected("not_found", 404) from None
            return _response(_read(app, scope, run))
        except CiRejected as exc:
            return _response({"error": exc.code}, exc.status)


    @app.get("/api/v1/ci/runs/{run_id}/feature-tests",tags=["CI"],dependencies=[Depends(bearer)],
             response_model=AdvisoryReport, responses=errors)
    @app.post("/api/v1/ci/runs/{run_id}/feature-tests",tags=["CI"],dependencies=[Depends(bearer)],
              response_model=FeatureAccepted, responses=errors, status_code=202,openapi_extra={
                  "parameters":[{"name":"Idempotency-Key","in":"header","required":True,"schema":{"type":"string"}}],
                  "requestBody":{"required":True,"content":{"application/json":{"schema":{
                      "type":"object","additionalProperties":False,"required":["pr_number","title","requirements"],
                      "properties":{"pr_number":{"type":"integer","minimum":1},"title":{"type":"string"},
                                    "requirements":{"type":"string","description":"One acceptance criterion per line."}}
                  }}}}
              })
    async def feature_tests(run_id: str, request: Request):
        """Optional PR check. Submit pr_number, title and newline-separated requirements as JSON and poll separately."""
        from aiqa.domain.pr_plan import document
        from aiqa.domain import pr_features
        import json
        try:
            scope = _scope(request)
            try:
                run = str(UUID(run_id))
            except ValueError:
                raise CiRejected("not_found",404) from None
            if request.method == "POST":
                key = _header(request, "Idempotency-Key", r"[a-zA-Z0-9_.:-]{1,128}")
                if request.query_params or request.headers.get("content-type","").split(";")[0] != "application/json":
                    raise CiRejected("expected_json",415)
                raw = bytearray()
                async for chunk in request.stream():
                    if len(raw)+len(chunk)>16000:
                        raise CiRejected("document_too_large",413)
                    raw.extend(chunk)
                try:
                    doc = document(json.loads(raw.decode("utf8")))
                except (ValueError, RecursionError):
                    raise CiRejected("invalid_document") from None

            def process():
                store = request.app.state.open_store()
                try:
                    migrate_store(store)
                    if request.method == "POST":
                        feature = pr_features.submit(store,request.app,scope,run,key,doc)
                        return _response(dict(feature_id=feature,advisory=True),202)
                    from aiqa.domain.pr_execution import expire
                    with store.transaction() as c:
                        expire(c,datetime.now(timezone.utc))
                    with store.read_transaction() as c:
                        return _response(pr_features.report(c,store.config.artifacts_dir,scope,run,
                                                            request.app.state.settings.public_origin or ""))
                finally:
                    store.close()
            return await run_in_threadpool(process)
        except CiRejected as exc:
            return _response({"error":exc.code},exc.status)
