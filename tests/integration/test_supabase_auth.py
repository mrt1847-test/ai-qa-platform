"""Hosted password sign-in with synthetic Supabase responses and a disposable store."""
import asyncio
import json
from uuid import UUID, uuid4

import httpx
import pytest

from aiqa.api.app import create_app
from aiqa.api.auth import bound_auth_store, enroll_worker
from aiqa.config import load_settings
from aiqa.hosted import bootstrap
from aiqa.hosted.preflight import HostedConfigurationError, validate_hosted_environment
from aiqa.store.database import StorageConfig
from aiqa.store.models import Actor
from tests.integration.test_hs2_postgres import pg_store
from tests.integration.test_hs4_hosted_runtime import hosted_env

ORIGIN = 'https://manage.example.test'
URL = 'https://storage.example.test'
UID = str(uuid4())
KEY = 'sb_publishable_fixture'
FORM = {'email': 'qa@example.test', 'password': ' a+&검사용문자열= '}
USER = {'id': UID, 'email': FORM['email'], 'email_confirmed_at': '2026-01-01T00:00:00Z'}
HEADERS = {'Origin': ORIGIN, 'X-Forwarded-Proto': 'https'}


def environment(root):
    env = {k: v for k, v in hosted_env(root).items() if not k.startswith('AIQA_OIDC_')}
    env.update(AIQA_SUPABASE_PUBLISHABLE_KEY=KEY, AIQA_HOSTED_SECRETS_JSON='{}')
    return env


def test_fly_preflight_without_oidc(tmp_path):
    env = environment(tmp_path)
    settings = validate_hosted_environment(env)
    assert settings.oidc is None and KEY not in repr(settings)
    del env['AIQA_HOSTED_SECRETS_JSON']
    assert validate_hosted_environment(env).supabase_login
    for value in ('', 'sb_secret_invalid', 'sb_publishable_invalid\nkey'):
        with pytest.raises(HostedConfigurationError) as exc:
            validate_hosted_environment(dict(env, AIQA_SUPABASE_PUBLISHABLE_KEY=value))
        assert 'AIQA_SUPABASE_PUBLISHABLE_KEY' in exc.value.fields
    with pytest.raises(HostedConfigurationError):
        validate_hosted_environment(dict(hosted_env(tmp_path), AIQA_SUPABASE_PUBLISHABLE_KEY=KEY))


def settings_for(root):
    return load_settings(dict(environment(root), AIQA_DATABASE_BACKEND='sqlite', AIQA_ARTIFACT_BACKEND='local'))


def provider(request):
    assert request.url.host == 'storage.example.test'
    if request.url.path == '/auth/v1/admin/users/' + UID:
        assert request.headers['apikey'] == 'synthetic-storage-key'
        return httpx.Response(200, json=USER)
    assert request.headers['apikey'] == KEY
    assert 'synthetic-storage-key' not in str(request.headers)
    if request.method == 'POST':
        assert str(request.url) == URL + '/auth/v1/token?grant_type=password'
        assert json.loads(request.content) == FORM
        return httpx.Response(200, json={'access_token': 'private-token', 'expires_in': 3600,
                                       'refresh_token': 'never-store', 'user': USER})
    assert request.url.path == '/auth/v1/user'
    assert request.headers['authorization'] == 'Bearer private-token'
    return httpx.Response(200, json=USER)


def browser(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=HEADERS)


def test_bootstrap_login_and_revocation(tmp_path, monkeypatch, capsys):
    settings = settings_for(tmp_path)
    check_login(settings, monkeypatch, capsys)


def test_postgres_login_and_revocation(pg_store, monkeypatch, capsys):
    from dataclasses import replace
    settings = replace(settings_for(pg_store.config.runtime_root), database_backend='postgres',
                       database_url=pg_store.config.database_url)
    monkeypatch.setattr(StorageConfig, 'from_settings', lambda _: pg_store.config)
    check_login(settings, monkeypatch, capsys)


def check_login(settings, monkeypatch, capsys):
    transport = httpx.MockTransport(provider)
    monkeypatch.setattr(bootstrap, 'validate_hosted_environment', lambda: settings)
    args = ['--user-id', UID, '--project-key', 'qa', '--project-name', 'Android QA']
    assert bootstrap.main(args, transport=transport) == 0
    admin = json.loads(capsys.readouterr().out)
    assert bootstrap.main(args, transport=transport) == 0
    assert json.loads(capsys.readouterr().out) == admin
    app = create_app(settings, supabase_auth_transport=transport)
    project = admin['project_id']
    path = '/ui/projects/' + project + '/overview'
    store = app.state.open_store()
    with bound_auth_store(store):
        token = enroll_worker(Actor(UUID(admin['actor_id']), UUID(project), False), str(uuid4()), 'recording')
    store.close()

    async def run():
        async with browser(app) as client:
            assert (await client.get('/')).headers['location'] == '/ui/login'
            page = await client.get('/ui/login')
            assert 'type="password"' in page.text and 'type="email"' in page.text
            assert 'OIDC' not in page.text and KEY not in page.text and 'name="project_id"' not in page.text
            assert (await client.get(path)).status_code == 303
            assert (await client.get('/api/v1/projects')).status_code == 401
            assert (await client.get('/api/v1/health')).status_code == 200
            bearer = {'Authorization': 'Bearer ' + token}
            beat = await client.post('/api/v1/worker/heartbeats', headers=bearer, json={'boot_id': 'pc'})
            assert beat.status_code == 200
            apk = await client.get(f'/api/v1/projects/{project}/app-builds/{uuid4()}/content', headers=bearer)
            assert apk.status_code == 404
            assert (await client.get('/api/v1/projects/' + project + '/overview',
                                     headers={'Authorization': 'Bearer fake'})).status_code == 401
            assert (await client.post('/ui/login?project_id=' + str(uuid4()), data=FORM)).status_code == 403
            login = await client.post('/ui/login', data=FORM)
            assert login.status_code == 303 and login.headers['location'] == path
            assert (await client.get('/')).headers['location'] == path
            assert all('HttpOnly' in cookie and 'Secure' in cookie for cookie in login.headers.get_list('set-cookie'))
            assert 'private-token' not in str(login.headers)
            overview = await client.get(path)
            assert overview.status_code == 200 and '/ui/logout' in overview.text
            assert (await client.get('/api/v1/projects')).json()['items'][0]['project_id'] == project
            assert 'id="create-project"' not in (await client.get('/ui/projects')).text
            assert (await client.get('/api/v1/session/csrf')).json()['project_id'] == project
            timeline = f'/api/v1/projects/{project}/recordings/{uuid4()}/timeline'
            async def poll(site, token=client.cookies['aiqa_csrf']):
                req = client.build_request('GET', timeline, headers={
                    'Sec-Fetch-Site': site, 'X-CSRF-Token': token})
                req.headers.pop('origin', None)
                return (await client.send(req)).status_code
            assert await poll('same-origin') == 404  # Authenticated, missing recording
            assert await poll('cross-site') == 403
            assert await poll('same-origin', 'invalid') == 403
            assert (await client.get('/api/v1/projects/' + str(uuid4()) + '/overview')).status_code == 404
            assert (await client.post('/ui/logout', headers={'Origin': 'https://other.test'})).status_code == 403
            cookie = client.cookies['aiqa_session']
            assert (await client.post('/ui/logout')).status_code == 303
            assert 'aiqa_session' not in client.cookies and 'aiqa_csrf' not in client.cookies
            assert (await client.get('/api/v1/projects', headers={'Cookie': 'aiqa_session=' + cookie})).status_code == 401
            assert (await client.post('/ui/login', data=FORM)).status_code == 303
            store = app.state.open_store()
            with store.transaction() as db:
                assert db.execute('SELECT issuer,subject FROM oidc_identities').fetchone()[:] == (URL + '/auth/v1', UID)
                assert db.execute('SELECT COUNT(*) FROM browser_mutation_receipts').fetchone()[0] == 0
                db.execute("UPDATE project_memberships SET revoked_at='2026-01-01'")
            store.close()
            assert (await client.get('/api/v1/projects')).status_code == 401
            assert (await client.post('/ui/login', data=FORM)).status_code == 403
    asyncio.run(run())


def test_local_profile_does_not_activate_password_login(tmp_path):
    settings = load_settings({'AIQA_RUNTIME_ROOT': str(tmp_path), 'AIQA_SUPABASE_PUBLISHABLE_KEY': KEY})
    app = create_app(settings)
    async def run():
        async with browser(app) as client:
            assert (await client.get('/ui/login')).status_code == 403
            assert (await client.post('/ui/login', data=FORM)).status_code == 405
    asyncio.run(run())


def test_invalid_admin_does_not_create_project(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bootstrap, 'validate_hosted_environment', lambda: settings_for(tmp_path))
    monkeypatch.setattr(bootstrap, 'open_store', lambda *_: pytest.fail('unexpected write'))
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=dict(USER, id=str(uuid4()))))
    for uid in (UID, FORM['email']):
        assert bootstrap.main(['--user-id', uid, '--project-key', 'qa', '--project-name', 'QA'],
                              transport=transport) == 1
        assert uid not in capsys.readouterr().err


def test_bad_origin_body_and_provider_errors(tmp_path):
    replies = []
    def send(request):
        return replies.pop(0)
    app = create_app(settings_for(tmp_path), supabase_auth_transport=httpx.MockTransport(send))

    async def run():
        async with browser(app) as client:
            assert (await client.post('/ui/login', data=FORM, headers={'Origin': 'https://other.test'})).status_code == 403
            assert (await client.post('/ui/login', data={'password': 'x' * 17000})).status_code == 413
            assert (await client.post('/ui/login', data={'email': FORM['email']})).status_code == 400
            for status, expected in [(400, 401), (429, 429), (500, 503), (302, 503), (200, 503)]:
                replies.append(httpx.Response(status, text='secret-error', headers={'Location': 'https://other.test'}))
                result = await client.post('/ui/login', data=FORM)
                assert result.status_code == expected
                assert 'secret-error' not in result.text and '검사용문자열' not in result.text
                assert 'set-cookie' not in result.headers and not replies
            for user in (dict(USER, email_confirmed_at=None), dict(USER, is_anonymous=True), dict(USER, id=str(uuid4()))):
                replies.extend([httpx.Response(200, json={'user': USER, 'access_token': 'token', 'expires_in': 3600}),
                                httpx.Response(200, json=user)])
                result = await client.post('/ui/login', data=FORM)
                assert result.status_code in (401, 503) and 'set-cookie' not in result.headers and not replies
    asyncio.run(run())
