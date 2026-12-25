"""Hosted HTML sign-in. Credentials never enter the mutation receipt pipeline."""
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from aiqa.api.auth import _set_session_cookies
from aiqa.api.hosted_session import start_supabase_session
from aiqa.domain.projects import MembershipDenied
from aiqa.security.supabase_auth import LoginLimited, LoginRejected, LoginUnavailable, auth_issuer, sign_in
from aiqa.web.routes import password_page


def _login(request, email, password, project):
    settings = request.app.state.settings
    issuer = auth_issuer(settings.supabase_url)
    start = datetime.now(timezone.utc)
    subject, ttl = sign_in(issuer, settings.supabase_publishable_key, email, password,
                           transport=request.app.state.supabase_auth_transport)
    store = request.app.state.open_store()
    try:
        with store.transaction() as connection:
            return start_supabase_session(connection, issuer, subject, settings.public_origin,
                                          project, start + timedelta(seconds=ttl))
    finally:
        store.close()


async def post_password(request: Request):
    settings = request.app.state.settings
    if not settings.supabase_login or request.headers.getlist('origin') != [settings.public_origin]:
        return password_page(request, 403, '공식 AIQA 주소에서 다시 로그인해 주세요.')
    if request.headers.get('content-type', '').split(';')[0].strip() != 'application/x-www-form-urlencoded':
        return password_page(request, 415, '로그인 화면에서 다시 입력해 주세요.')
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 16384:
            return password_page(request, 413, '입력한 내용이 너무 깁니다.')
        raw.extend(chunk)
    try:
        data = parse_qs(raw.decode(), strict_parsing=True, keep_blank_values=True, errors='strict', max_num_fields=2)
        email, password = data['email'][0].strip(), data['password'][0]
        if not email or len(email) > 320 or not password:
            raise ValueError
        selected = request.query_params.get('project_id')
        project = UUID(selected) if selected is not None else None
    except (KeyError, ValueError):
        return password_page(request, 400, '이메일과 비밀번호, 로그인 주소를 확인해 주세요.')
    try:
        session = await run_in_threadpool(_login, request, email, password, project)
    except LoginRejected:
        return password_page(request, 401, '이메일과 비밀번호 또는 이메일 인증 상태를 확인해 주세요.')
    except LoginLimited:
        return password_page(request, 429, '로그인 시도가 많습니다. 잠시 후 다시 시도해 주세요.')
    except LoginUnavailable:
        return password_page(request, 503, '로그인 서비스에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.')
    except MembershipDenied:
        return password_page(request, 403, '이 프로젝트에 접근할 권한이 없습니다. 관리자에게 문의해 주세요.')
    response = RedirectResponse(f'/ui/projects/{session.actor.project_scope}/overview', status_code=303,
                                headers={'Cache-Control': 'no-store'})
    _set_session_cookies(response, session)
    return response


def post_logout(request: Request):
    if request.headers.getlist('origin') != [request.app.state.settings.public_origin]:
        return password_page(request, 403, '공식 AIQA 주소에서 다시 시도해 주세요.')
    store = request.app.state.open_store()
    try:
        with store.transaction() as connection:
            connection.execute('DELETE FROM browser_sessions WHERE session_id = ? AND project_scope = ?',
                               (request.cookies['aiqa_session'], str(request.state.hosted_project)))
    finally:
        store.close()
    response = RedirectResponse('/ui/login', status_code=303, headers={'Cache-Control': 'no-store'})
    for name in ('aiqa_session', 'aiqa_csrf'):
        response.delete_cookie(name, secure=True, httponly=True, samesite='strict')
    return response
