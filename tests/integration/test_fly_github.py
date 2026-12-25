"""The checked-in GitHub deployment can be commissioned without a CLI probe."""
import asyncio
import base64
from pathlib import Path
import re
import tomllib
from unittest.mock import patch

import httpx
import pytest


def manifest():
    return tomllib.loads((Path(__file__).resolve().parents[2] / 'fly.toml').read_text(encoding='utf8'))


def fly_env():
    config = manifest()
    return {**config['env'], 'FLY_APP_NAME': config['app']}


def test_master_fly_manifest_wakes_on_request_and_accepts_only_runtime_keys():
    from aiqa.hosted.preflight import validate_hosted_environment
    config = manifest()
    assert config['app'] == 'ai-qa-platform' and config['primary_region'] == 'nrt'
    assert config['build']['dockerfile'] == 'Dockerfile'
    assert config['processes'] == {'app': 'python -B -m aiqa.hosted.fly_entry'}
    service, = config['services']
    assert service['processes'] == ['app']
    assert service['internal_port'] == int(config['env']['AIQA_PORT']) == 8000
    assert service['auto_stop_machines'] == 'stop' and service['auto_start_machines'] is True
    assert service['min_machines_running'] == 0
    assert service['ports'][0]['force_https'] and service['ports'][1]['handlers'] == ['tls', 'http']
    assert config['vm'] == [dict(cpu_kind='shared', cpus=1, memory='512mb')]
    runtime = dict(AIQA_DATABASE_URL='postgresql://test:fixture@db.test/postgres?sslmode=require',
                   AIQA_SUPABASE_URL='https://storage.example.test', AIQA_SUPABASE_SERVICE_KEY='sb_secret_test',
                   AIQA_SUPABASE_PUBLISHABLE_KEY='sb_publishable_test', AIQA_TRUSTED_PROXIES='192.0.2.1/32',
                   AIQA_RECEIPT_HMAC_KEY=base64.b64encode(bytes(range(32))).decode())
    assert not set(runtime).intersection(config['env'])
    assert 'AIQA_HOSTED_SECRETS_JSON' not in config['env']
    settings = validate_hosted_environment({**fly_env(), **runtime})
    assert settings.supabase_login and settings.public_origin == 'https://ai-qa-platform.fly.dev'
    assert settings.supabase_bucket == 'private-evidence'


def test_first_start_is_isolated_from_the_product_and_forwards_no_headers(monkeypatch):
    from aiqa.hosted import fly_entry
    calls = []
    monkeypatch.setattr(fly_entry.uvicorn, 'run', lambda app, **kwargs: calls.append((app, kwargs)))
    with patch.dict('os.environ', fly_env(), clear=True):
        assert fly_entry.main() == 0
    (app, options), = calls
    assert app is fly_entry.setup_app and options['proxy_headers'] is False
    assert options['host'] == '0.0.0.0' and options['port'] == 8000
    assert options['access_log'] is False


@pytest.mark.parametrize('name', ['AIQA_SUPABASE_URL', 'AIQA_SUPABASE_PUBLISHABLE_KEY',
    'AIQA_SUPABASE_SERVICE_KEY', 'AIQA_DATABASE_URL', 'AIQA_RECEIPT_HMAC_KEY',
    'AIQA_HOSTED_SECRETS_JSON', 'AIQA_TRUSTED_PROXIES', 'AIQA_OIDC_ISSUER', 'OPENAI_API_KEY',
    'FLY_APP_NAME'])
def test_never_serve_setup_on_partial_configuration_or_wrong_app(name, capsys, monkeypatch):
    from aiqa.hosted import fly_entry
    monkeypatch.setattr(fly_entry.uvicorn, 'run', lambda *a, **kw: pytest.fail('must fail preflight'))
    with patch.dict('os.environ', {**fly_env(), name: 'private-marker'}, clear=True):
        assert fly_entry.main() == 1
    err = capsys.readouterr().err
    assert 'Hosted configuration invalid' in err and 'private-marker' not in err


def test_ready_app_dispatches_to_existing_hosted_entry(monkeypatch):
    from aiqa.hosted import fly_entry
    from aiqa.hosted import entry
    monkeypatch.setattr(entry, 'main', lambda: 42)
    with patch.dict('os.environ', {**fly_env(), 'AIQA_TRUSTED_PROXIES': '192.0.2.1/32'}, clear=True):
        assert fly_entry.main() == 42


@pytest.mark.parametrize('peer,mask', [('192.0.2.10', 32), ('fd00::a', 128)])
def test_only_operator_logs_show_peer_and_browser_gets_a_fresh_matching_code(peer, mask, capsys):
    from aiqa.hosted.fly_entry import setup_app
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=setup_app, client=(peer, 443)),
                                     base_url='https://ai-qa-platform.fly.dev') as client:
            page = await client.get('/')
            assert page.status_code == 200 and '/setup/peer' in page.text
            assert (await client.get('/api/v1/health')).status_code == 503
            assert (await client.get('/ui/login')).status_code == 503
            assert (await client.post('/setup/peer', content='private-marker')).status_code != 200
            assert not capsys.readouterr().out
            codes = set()
            for _ in range(2):
                response = await client.get('/setup/peer?private-marker', headers={
                    'X-Forwarded-For': '198.51.100.1', 'Fly-Client-IP': '198.51.100.2',
                    'Authorization': 'Bearer private-marker'})
                assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
                line = capsys.readouterr().out.strip()
                match = re.fullmatch(r'AIQA_PROXY_CHECK code=([a-f0-9]{12}) peer=' + re.escape(f'{peer}/{mask}'), line)
                assert match and match[1] in response.text and peer not in response.text
                assert 'private-marker' not in response.text and '198.51.100' not in response.text
                codes.add(match[1])
            assert len(codes) == 2
    asyncio.run(run())


def test_live_setup_server_matches_socket_even_with_forwarded_headers(capsys):
    import socket
    import threading
    import time
    import uvicorn
    from aiqa.hosted.fly_entry import setup_app

    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(setup_app, proxy_headers=False, access_log=False,
                                                ws='none', log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False) as browser:
                assert 'AIQA 초기 설정' in browser.get('/').text
                result = browser.get('/setup/peer', headers={'X-Forwarded-For': '198.51.100.23'})
                code = re.search(r'<code>([a-f0-9]{12})</code>', result.text)[1]
                assert f'code={code} peer=127.0.0.1/32' in capsys.readouterr().out
                assert browser.get('/api/v1/health').status_code == 503
        finally:
            server.should_exit = True
            thread.join(timeout=5)
        assert not thread.is_alive()
