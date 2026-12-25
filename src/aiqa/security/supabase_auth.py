"""Server-side Supabase Auth. No persistence, redirects or user-controlled destinations."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit
from uuid import UUID


class LoginRejected(Exception):
    pass


class LoginUnavailable(Exception):
    pass


class LoginLimited(Exception):
    pass


def valid_publishable_key(value):
    return isinstance(value, str) and re.fullmatch(r'sb_publishable_[A-Za-z0-9_-]+', value) is not None


def auth_issuer(url: str) -> str:
    parsed = urlsplit(url or '')
    if (parsed.scheme != 'https' or not parsed.hostname or '@' in parsed.netloc
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment
            or any(c.isspace() or c in '\\?#' for c in url)):
        raise ValueError('AIQA_SUPABASE_URL must be an HTTPS origin')
    return url.rstrip('/') + '/auth/v1'


def _request(client, method, url, headers, **kwargs):
    import httpx

    try:
        with client.stream(method, url, headers=headers, **kwargs) as response:
            if response.status_code == 429:
                raise LoginLimited
            if response.status_code in (400, 401, 403, 422):
                raise LoginRejected
            if response.status_code != 200:
                raise LoginUnavailable
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > 256 * 1024:
                    raise LoginUnavailable
                data.extend(chunk)
            result = json.loads(data)
            if isinstance(result, dict):
                return result
    except (httpx.HTTPError, ValueError, RecursionError):
        pass
    raise LoginUnavailable


def _confirmed_id(user):
    if (not isinstance(user, dict) or not user.get('email_confirmed_at')
            or not user.get('email') or user.get('is_anonymous') or user.get('deleted_at')):
        raise LoginRejected
    try:
        return str(UUID(str(user.get('id'))))
    except ValueError:
        raise LoginUnavailable from None


def _client(transport):
    import httpx
    return httpx.Client(timeout=10, follow_redirects=False, trust_env=False, transport=transport)


def verify_admin_user(issuer, service_key, uid, *, transport=None):
    """Operator CLI only. Check the exact account before writing the first project."""
    subject = str(UUID(uid))
    headers = {'apikey': service_key}
    if not service_key.startswith('sb_secret_'):
        headers['Authorization'] = 'Bearer ' + service_key
    with _client(transport) as client:
        user = _request(client, 'GET', f'{issuer}/admin/users/{subject}', headers)
    if _confirmed_id(user) != subject:
        raise LoginRejected
    return subject


def sign_in(issuer, publishable_key, email, password, *, transport=None):
    """Resolve the authenticated UUID online. Only the ID and lifetime leave this function."""
    headers = {'apikey': publishable_key}
    with _client(transport) as client:
        result = _request(client, 'POST', issuer + '/token?grant_type=password', headers,
                          json={'email': email, 'password': password})
        token = result.get('access_token')
        ttl = result.get('expires_in')
        if (not isinstance(token, str) or not 0 < len(token) <= 65536 or not token.isascii()
                or not token.isprintable() or type(ttl) is not int or ttl < 1):
            raise LoginUnavailable
        subject = _confirmed_id(result.get('user'))
        user = _request(client, 'GET', issuer + '/user', {**headers, 'Authorization': 'Bearer ' + token})
        if _confirmed_id(user) != subject:
            raise LoginRejected
        return subject, min(ttl, 8 * 3600)
