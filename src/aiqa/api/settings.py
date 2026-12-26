"""Project defaults and the settings page. Approved case rows are not rewritten here."""

from __future__ import annotations
from aiqa.contracts.mobile_agent_engine import is_openai_endpoint

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.routing import APIRouter
from aiqa.api.mutations import BrowserMutationRoute

from aiqa.api.auth import (
    AuthRequired,
    CsrfRejected,
    OriginRejected,
    ProjectHidden,
    authorize_browser,
    authorize_page,
    require_browser_access,
    bound_auth_store,
)
from aiqa.domain.model_bindings import ForeignSecret, bind_model_store, save_model_binding_revision
from aiqa.security.secrets import SecretUnavailable, SecretValidationError, bind_secret_store
from aiqa.models import safety
from aiqa.store.database import migrate_store
from aiqa.store.models import ModelBindingInput, SecretInput, SecretRef
from aiqa.web.routes import UiQueryState, render_template

router = APIRouter(prefix="/api/v1", route_class=BrowserMutationRoute)
pages = APIRouter(route_class=BrowserMutationRoute)
_ROLES = ("authoring", "verification", "healing", "maintenance")


def install_settings(application: FastAPI) -> None:
    """Attach settings routes. This does not open SQLite."""

    application.include_router(router)
    application.include_router(pages)
    from aiqa.api.audit import install_audit

    install_audit(application)


@router.get("/projects/{project_id}/settings")
async def get_settings(project_id: str, request: Request) -> JSONResponse:
    project = _uuid(project_id)
    if isinstance(project, JSONResponse):
        return project
    with _bound(request):
        try:
            authorize_browser(request, project, "settings")
            view = _read(project)
        except (CsrfRejected, OriginRejected):
            return _error(403, "permission", "request was rejected", {})
        except AuthRequired:
            return _error(401, "unauthorized", "session is missing", {})
        except ProjectHidden:
            return _error(404, "not_found", "settings were not found", {})
    return JSONResponse(status_code=200, content=view)


@router.patch("/projects/{project_id}/settings")
async def patch_settings(project_id: str, request: Request) -> JSONResponse:
    rejected = _idempotency(request)
    if rejected is not None:
        return rejected
    project = _uuid(project_id)
    if isinstance(project, JSONResponse):
        return project
    payload = await _body(request)
    if isinstance(payload, JSONResponse):
        return payload
    if payload.get("expand_approved_case_id"):
        return _error(422, "validation", "approved scope needs a new version", {})
    try:
        expected, timeout = _validated_limits(payload)
    except (TypeError, ValueError):
        return JSONResponse(status_code=422, content={"error":{"code":"validation","message":"invalid settings","fields":{"timeout_seconds":["integer 1..600 required"]},"retryable":False,"request_id":str(uuid4())},"submitted":{key:payload[key] for key in ("expected_lock","timeout_seconds","failure_policy","retention","healing_scope") if key in payload}})
    if timeout < 1 or timeout > 600:
        return _error(422, "validation", "invalid settings", {})
    failure = str(payload.get("failure_policy", "stop_on_non_pass"))
    retention = str(payload.get("retention", "default"))
    scope = str(payload.get("healing_scope", ""))
    with _bound(request):
        try:
            authorize_browser(request, project, "settings")
            stored = _write(project, expected, failure, retention, timeout, scope)
        except (CsrfRejected, OriginRejected):
            return _error(403, "permission", "request was rejected", {})
        except AuthRequired:
            return _error(401, "unauthorized", "session is missing", {})
        except ProjectHidden:
            return _error(404, "not_found", "settings were not found", {})
        except _StaleLock:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "conflict",
                        "message": "settings changed",
                        "fields": {},
                        "retryable": False,
                        "request_id": str(uuid4()),
                    },
                    "submitted": {"failure_policy": failure, "healing_scope": scope, "timeout_seconds": timeout},
                },
            )
    return JSONResponse(status_code=200, content=stored)


@router.put("/projects/{project_id}/ai-safety")
async def update_safety(project_id: str, request: Request) -> JSONResponse:
    # BrowserMutationRoute authenticates the admin before receipt lookup.
    project = UUID(project_id)
    payload = await request.json()
    if (set(payload) != {"paused", "revision"} or type(payload["paused"]) is not bool
            or type(payload["revision"]) is not int or payload["revision"] < 0):
        return _error(422, "validation", "invalid AI control", {})
    from aiqa.api.mutations import current_mutation_store
    with current_mutation_store().transaction() as db:
        if not safety.set_paused(db, project, request.state.browser_actor.actor_id,
                                 payload["revision"], payload["paused"]):
            return _error(409, "conflict", "AI settings changed", {})
        revision, paused = safety.control(db, project)
    return JSONResponse({"revision": revision, "paused": paused})


@pages.get("/ui/projects/{project_id}/settings/ai-safety", response_class=HTMLResponse)
def safety_panel(project_id: str, request: Request) -> HTMLResponse:
    from aiqa.domain.versions import _bound_store
    try:
        project = UUID(project_id)
        with _bound(request):
            require_browser_access(authorize_page(request, project), project, "manage_ai")
            data = safety.dashboard(_bound_store()._connection, project)
    except (ValueError, OriginRejected, ProjectHidden, AuthRequired):
        return HTMLResponse(status_code=403, content="관리자 권한이 필요합니다.")
    response = render_template(request, "components/ai_safety.html",
                               {"request": request, "project_id": str(project), "safety": data})
    response.headers["Cache-Control"] = "no-store"
    return response


@pages.get("/ui/projects/{project_id}/settings", response_class=HTMLResponse)
def settings_page(project_id: str, request: Request) -> HTMLResponse:
    project = _uuid(project_id)
    if isinstance(project, JSONResponse):
        return HTMLResponse(status_code=404, content="설정을 찾지 못했습니다.")
    with _bound(request):
        try:
            actor = authorize_page(request, project)
            try:
                require_browser_access(actor, project, "manage_ai")
            except OriginRejected:
                admin = False
            else:
                admin = True
            view = _read(project)
            from aiqa.api.audit import list_audit, list_workers, storage_view

            audits = list_audit(project, "", "", 25)
            workers = list_workers(project)
            storage = storage_view(project)
            from aiqa.web.usage_context import usage_view
            from aiqa.domain.versions import _bound_store
            usage = usage_view(_bound_store()._connection,project)
            space = storage
            panel = safety.dashboard(_bound_store()._connection, project) if admin else None
        except (OriginRejected, ProjectHidden, AuthRequired):
            return HTMLResponse(status_code=401, content="이 화면을 볼 권한이 없습니다.")
    context = {
        "shell": True,
        "title": "기본 설정",
        "heading": "기본 설정",
        "section": "list",
        "connected": True,
        "state": "ready",
        "dirty": False,
        "query": UiQueryState("", "name", "", "", ""),
        "crumbs": (("설정", f"/ui/projects/{project}/settings"),),
        "list_href": "/ui/projects",
        "detail_href": f"/ui/projects/{project}/settings",
        "request": request,
        "project_id": str(project),
        "settings": view,
        "safety": panel,
        "deployment_managed_secrets": request.app.state.secret_resolver.deployment_managed,
        "roles": _ROLES,
        "openai_checks": request.app.state.settings.model_provider.mode == "openai",
        "model_choices": ("gpt-6-luna", "gpt-5", "gpt-5-mini", "gpt-5-nano"),
        "is_openai_endpoint": is_openai_endpoint,
        "audits": audits["items"],
        "workers": workers,
        "storage": storage,
        "usage":usage,
        "space": space,
    }
    return render_template(request, "settings.html", context)


@pages.post("/ui/projects/{project_id}/settings")
async def settings_save(project_id: str, request: Request) -> JSONResponse:
    rejected = _idempotency(request)
    if rejected is not None:
        return rejected
    project = _uuid(project_id)
    if isinstance(project, JSONResponse):
        return project
    payload = await _body(request)
    if isinstance(payload, JSONResponse):
        return payload
    if payload.get("expand_approved_case_id"):
        return _error(422, "validation", "approved scope needs a new version", {})
    roles = payload.get("roles", [])
    if type(roles) is not list:
        return _error(422, "validation", "invalid settings", {})
    fields = {}
    seen = set()
    for item in roles:
        if type(item) is not dict or item.get('role') not in _ROLES or item.get('role') in seen:
            return _error(422, "validation", "역할을 다시 확인해 주세요.", {})
        role = item['role']
        seen.add(role)
        if item.get('mode') not in {None, 'keep', 'replace', 'bind_ref'}:
            return _error(422, "validation", "연결 해제는 아직 지원하지 않습니다.", {})
        if item.get('mode') in {'replace', 'bind_ref'}:
            from urllib.parse import urlsplit
            required = ('endpoint', 'model', 'key') if item['mode'] == 'replace' else ('endpoint', 'model')
            for key in required:
                if type(item.get(key)) is not str or not item[key].strip():
                    fields[f'{key}-{role}'] = ['교체할 연결의 값을 입력해 주세요.']
            if f'endpoint-{role}' not in fields:
                try:
                    parsed_endpoint = urlsplit(item['endpoint'])
                    if parsed_endpoint.scheme != 'https' or not parsed_endpoint.hostname or parsed_endpoint.username or parsed_endpoint.password:
                        fields[f'endpoint-{role}'] = ['사용자 정보가 없는 HTTPS 주소를 입력해 주세요.']
                except ValueError:
                    fields[f'endpoint-{role}'] = ['HTTPS 주소를 확인해 주세요.']
            if item['mode'] == 'bind_ref':
                try:
                    _selected_key_ref(project, item)
                except (ValueError, TypeError, KeyError):
                    fields[f'key-ref-{role}'] = ['이 프로젝트에 등록된 키 참조를 선택해 주세요.']
    if fields:
        return _error(422, 'validation', '모델 연결 입력을 확인해 주세요.', fields)
    try:
        expected, timeout = _validated_limits(payload)
    except (TypeError, ValueError):
        return JSONResponse(status_code=422, content={"error":{"code":"validation","message":"invalid settings","fields":{"timeout_seconds":["integer 1..600 required"]},"retryable":False,"request_id":str(uuid4())},"submitted":{key:payload[key] for key in ("expected_lock","timeout_seconds","failure_policy","retention","healing_scope") if key in payload}})
    with _bound(request):
        try:
            actor = authorize_browser(request, project, "settings")
            prior = _read(project)
            for item in roles:
                if type(item) is not dict:
                    continue
                if item.get('mode') == 'keep':
                    continue
                key = item.get("key", "")
                model = item.get("model", "")
                if item.get('mode') == 'bind_ref':
                    key_ref = _selected_key_ref(project, item)
                elif type(key) is str and key and type(model) is str and model:
                    secret = request.app.state.secret_resolver.put(actor, SecretInput(value=key, name=str(item.get("role", ""))))
                    key_ref = SecretRef(project, secret.ref_id, secret.revision)
                else:
                    continue
                previous = next((b for b in reversed(prior["bindings"]) if b["role"] == item["role"]), None)
                endpoint = str(item.get('endpoint', 'https://model.local'))
                if (previous and previous["endpoint"] == endpoint and previous["model"] == model
                        and previous["key_ref"] == {"project_id": str(project), "ref_id": str(key_ref.ref_id),
                                                     "revision": key_ref.revision}):
                    continue
                provider = "local"
                if is_openai_endpoint(endpoint):
                    provider = "openai"
                elif previous and previous["endpoint"] == endpoint:
                    provider = previous["provider"]
                save_model_binding_revision(
                    ModelBindingInput(
                        project_id=project,
                        actor_id=actor.actor_id,
                        name=str(item.get("role", "")),
                        role=str(item.get("role", "")),
                        provider=provider,
                        endpoint_kind="https",
                        endpoint=endpoint,
                        model=model,
                        key_ref=key_ref,
                        prompt_hash="sha256:" + ("ab" * 32),
                        tariff_id="t1",
                        compatibility_status="unchecked",
                        binding_id=UUID(previous['binding_id']) if previous else None,
                    )
                )
            stored = _write(
                project,
                expected,
                str(payload.get("failure_policy", "stop_on_non_pass")),
                str(payload.get("retention", "default")),
                timeout,
                str(payload.get("healing_scope", "")),
            )
        except (CsrfRejected, OriginRejected):
            return _error(403, "permission", "request was rejected", {})
        except (ProjectHidden, AuthRequired):
            return _error(401, "unauthorized", "session is missing", {})
        except _StaleLock:
            return _error(409, "conflict", "settings changed", {})
        except ForeignSecret:
            return _error(404, 'not_found', '선택한 키 참조를 사용할 수 없습니다.', {})
        except SecretValidationError as exc:
            return _error(422, 'validation', '키 입력을 확인해 주세요.', exc.fields)
        except SecretUnavailable:
            if request.app.state.secret_resolver.deployment_managed:
                return _error(503, 'deployment_managed_secret', '키는 서버 배포 설정에서 관리합니다. 배포 후 참조를 등록해 주세요.', {})
            return _error(500, 'unavailable', 'secret storage is unavailable', {})
    return JSONResponse(status_code=201, content=stored)


def _selected_key_ref(project: UUID, item: dict) -> SecretRef:
    ref = item.get('key_ref')
    if (type(ref) is not dict or set(ref) != {'project_id', 'ref_id', 'revision'}
            or type(ref['project_id']) is not str or type(ref['ref_id']) is not str
            or type(ref['revision']) is not int or ref['revision'] < 1 or item.get('key')):
        raise ValueError('invalid key reference')
    ref_project, ref_id = UUID(ref['project_id']), UUID(ref['ref_id'])
    if ref_project != project:
        raise ValueError('invalid key reference')
    return SecretRef(project, ref_id, ref['revision'])


def _validated_limits(payload):
    expected=payload.get('expected_lock',0)
    timeout=payload.get('timeout_seconds',600)
    if type(expected) is not int or expected < 0 or type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError('invalid limits')
    return expected,timeout


def _read(project: UUID) -> dict[str, object]:
    from aiqa.domain.versions import _bound_store

    with _bound_store().read_transaction(fail_fast=True) as connection:
        row = connection.execute(
            """
            SELECT lock_version, failure_policy, retention, timeout_seconds, healing_scope
            FROM project_settings
            WHERE project_id = ?
            """,
            (str(project),),
        ).fetchone()
        bindings = connection.execute(
            """
            SELECT binding_revisions.role, binding_revisions.model, binding_revisions.endpoint,
                   binding_revisions.binding_id, binding_revisions.revision_id, binding_revisions.revision, binding_revisions.provider,
                   binding_revisions.key_ref_id, binding_revisions.key_revision, s.name, s.availability
            FROM binding_revisions
            JOIN model_bindings
              ON model_bindings.project_id = binding_revisions.project_id
             AND model_bindings.binding_id = binding_revisions.binding_id
             AND model_bindings.latest_revision_id = binding_revisions.revision_id
            LEFT JOIN secret_refs s ON s.project_id = binding_revisions.project_id
             AND s.ref_id = binding_revisions.key_ref_id AND s.revision = binding_revisions.key_revision
            WHERE binding_revisions.project_id = ?
            ORDER BY binding_revisions.role, binding_revisions.created_at, binding_revisions.binding_id DESC
            """,
            (str(project),),
        ).fetchall()
        keys = connection.execute("""
            SELECT s.ref_id,s.revision,s.name,EXISTS (
                SELECT 1 FROM binding_revisions b
                WHERE b.project_id=s.project_id AND b.key_ref_id=s.ref_id AND b.key_revision=s.revision
            ) FROM secret_refs s
            WHERE s.project_id=? AND s.availability='available'
              AND NOT EXISTS (SELECT 1 FROM secret_refs newer WHERE newer.project_id=s.project_id
                              AND newer.ref_id=s.ref_id AND newer.revision>s.revision)
            ORDER BY s.name,s.ref_id""", (str(project),)).fetchall()
    if row is None:
        stored = {"lock_version": 0, "failure_policy": "stop_on_non_pass", "retention": "default", "timeout_seconds": 600, "healing_scope": ""}
    else:
        stored = {
            "lock_version": int(row[0]),
            "failure_policy": str(row[1]),
            "retention": str(row[2]),
            "timeout_seconds": int(row[3]),
            "healing_scope": str(row[4]),
        }
    stored["key_options"] = [{"ref_id": str(k[0]), "revision": int(k[1]), "name": str(k[2]), "model_key": bool(k[3])} for k in keys]
    stored["bindings"] = [
        {"role": str(item[0]), "model": str(item[1]), "endpoint": str(item[2]), "binding_id": str(item[3]), "revision_id": str(item[4]), "revision": int(item[5]), "provider": str(item[6]),
         "key_ref": {"project_id": str(project), "ref_id": str(item[7]), "revision": int(item[8])},
         "key_name": item[9], "key_available": item[10] == "available"}
        for item in bindings
    ]
    return stored


def _write(project: UUID, expected: int, failure: str, retention: str, timeout: int, scope: str) -> dict[str, object]:
    from aiqa.domain.versions import _bound_store

    with _bound_store().transaction() as connection:
        exists = connection.execute(
            "SELECT 1 FROM projects WHERE project_id = ?",
            (str(project),),
        ).fetchone()
        if exists is None:
            raise ProjectHidden("settings were not found")
        current = connection.execute(
            "SELECT lock_version FROM project_settings WHERE project_id = ?",
            (str(project),),
        ).fetchone()
        if current is None:
            if expected != 0:
                raise _StaleLock()
            connection.execute(
                """
                INSERT INTO project_settings (
                    project_id, lock_version, failure_policy, retention, timeout_seconds, healing_scope
                ) VALUES (?, 1, ?, ?, ?, ?)
                """,
                (str(project), failure, retention, timeout, scope),
            )
        else:
            updated = connection.execute(
                """
                UPDATE project_settings
                SET lock_version = lock_version + 1, failure_policy = ?, retention = ?,
                    timeout_seconds = ?, healing_scope = ?
                WHERE project_id = ? AND lock_version = ?
                """,
                (failure, retention, timeout, scope, str(project), expected),
            )
            if updated.rowcount != 1:
                raise _StaleLock()
    return _read(project)


class _StaleLock(Exception):
    """Another settings write landed first."""


@contextmanager
def _bound(request: Request) -> Iterator[None]:
    store = request.app.state.open_store()
    try:
        migrate_store(store)
        from aiqa.domain.versions import bind_case_store

        from aiqa.api.audit import bind_audit_store

        with bind_case_store(store):
            with bind_secret_store(store):
                with bind_model_store(store):
                    with bind_audit_store(store):
                        with bound_auth_store(store):
                            yield
    finally:
        store.close()


async def _body(request: Request) -> dict[str, object] | JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return _error(422, "validation", "body must be JSON", {"body": ["invalid"]})
    if type(payload) is not dict:
        return _error(422, "validation", "body must be an object", {"body": ["invalid"]})
    return payload


def _uuid(value: str) -> UUID | JSONResponse:
    try:
        return UUID(value)
    except ValueError:
        return _error(404, "not_found", "settings were not found", {})


def _idempotency(request: Request) -> JSONResponse | None:
    if not request.headers.get("idempotency-key"):
        return _error(422, "validation", "Idempotency-Key is required", {"Idempotency-Key": ["required"]})
    return None


def _error(status: int, code: str, message: str, fields: dict[str, list[str]]) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "fields": fields,
                "retryable": False,
                "request_id": str(uuid4()),
            }
        },
    )
