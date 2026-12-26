"""Hosted reverse-proxy HTTPS boundary. Importing this module opens no sockets."""

from __future__ import annotations

import logging
import re
from time import perf_counter
from ipaddress import ip_address, ip_network

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from aiqa.config import PROFILE_HOSTED, AppSettings


def install_https_boundary(application: FastAPI) -> None:
    """Reject forged Forwarded headers and public HTTP for the hosted profile."""

    application.add_middleware(HostedHttpsBoundaryMiddleware)


class HostedHttpsBoundaryMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = request.app.state.settings
        if not isinstance(settings, AppSettings) or settings.profile != PROFILE_HOSTED:
            return await call_next(request)

        started = perf_counter()
        status = 500
        try:
            response = await self._dispatch_hosted(request, call_next, settings)
            status = response.status_code
            elapsed = (perf_counter() - started) * 1000
            response.headers.append('Server-Timing', f'app;dur={elapsed:.1f}')
            return response
        finally:
            # Route templates only. Never log raw paths, query strings, or headers.
            if request.scope['path'].startswith('/ui/'):
                route = getattr(request.scope.get('route'), 'path', 'unmatched')
                logging.getLogger('uvicorn.error').info(
                    'page route=%s status=%d duration_ms=%.1f',
                    route, status, (perf_counter() - started) * 1000,
                )

    async def _dispatch_hosted(self, request, call_next, settings):
        client_host = request.client.host if request.client is not None else None
        forwarded = _has_forwarded(request)
        trusted = client_host is not None and is_trusted_proxy(client_host, settings.trusted_proxies)

        if forwarded and not trusted:
            return _refuse(403, "permission", "forwarded headers were refused")
        if not trusted:
            return _refuse(403, "permission", "direct access was refused")

        proto = request.headers.get("x-forwarded-proto", "").strip().lower()
        if proto != "https":
            return _refuse(403, "permission", "public HTTP was refused")

        if settings.supabase_login and _needs_browser(request):
            from aiqa.api.hosted_session import session_project
            from aiqa.security.supabase_auth import auth_issuer
            project = await run_in_threadpool(session_project, request, auth_issuer(settings.supabase_url))
            path = request.scope['path']
            if project is None:
                if request.method == 'GET' and path.startswith('/ui/'):
                    return RedirectResponse('/ui/login', status_code=303, headers={'Cache-Control': 'no-store'})
                return _refuse(401, 'unauthorized', 'session is missing')
            selected = re.match(r'^/(?:ui|api/v1)/projects/([^/]+)', path)
            if selected and selected.group(1) != str(project):
                return _refuse(404, 'not_found', 'project was not found')
            request.state.hosted_project = project
            response = await call_next(request)
            response.headers['Cache-Control'] = 'no-store'
            return response
        return await call_next(request)


def _needs_browser(request: Request) -> bool:
    path = request.scope['path']
    if path in {'/', '/ui/login', '/api/v1/health'} or path.startswith(('/static/', '/api/v1/worker/')):
        return False
    if ((request.method in ('GET','POST') and re.fullmatch(r'/api/v1/ci/runs/[^/]+/feature-tests',path))
            or (request.method == 'POST' and path == '/api/v1/ci/runs')
            or (request.method == 'GET' and re.fullmatch(r'/api/v1/ci/runs/[^/]+', path))):
        return False  # CI routes independently require their own bearer credential.
    # APK reads authenticate worker tokens in app_builds._authorize_read.
    if (request.method == 'GET' and request.headers.get('authorization', '').lower().startswith('bearer ')
            and re.fullmatch(r'/api/v1/projects/[^/]+/app-builds/[^/]+(?:/content)?', path)):
        return False
    return True


def is_trusted_proxy(client_host: str, trusted_proxies: tuple[str, ...]) -> bool:
    try:
        address = ip_address(client_host)
    except ValueError:
        return False
    for entry in trusted_proxies:
        try:
            if "/" in entry:
                if address in ip_network(entry, strict=False):
                    return True
            elif address == ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def _has_forwarded(request: Request) -> bool:
    return any(
        name in request.headers
        for name in ("forwarded", "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host")
    )


def _refuse(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "fields": {},
                "retryable": False,
                "request_id": "https-boundary",
            }
        },
    )
