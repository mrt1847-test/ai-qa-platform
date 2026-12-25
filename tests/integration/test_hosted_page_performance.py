"""Loopback PostgreSQL, real page routes and a synthetic external identity."""
import asyncio
import json
import logging
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
import pytest

from aiqa.domain.versions import bind_case_store, create_case
from aiqa.hosted import entry
from aiqa.hosted.bootstrap import bootstrap_first_admin
from aiqa.store.database import StorageConfig
from aiqa.store.models import Actor, ProjectCreate
from tests.integration.test_hs2_postgres import pg_store
from tests.integration.test_supabase_auth import FORM, UID, URL, browser, provider, settings_for


def test_hosted_timing_on_redirect_uses_only_route_template(tmp_path, caplog):
    from aiqa.api.app import create_app
    app = create_app(settings_for(tmp_path))

    async def run():
        async with browser(app) as client:
            return await client.get('/ui/projects/private-marker/overview?q=private-search')

    with caplog.at_level(logging.INFO, logger='uvicorn.error'):
        response = asyncio.run(run())
    assert response.status_code == 303
    assert response.headers.get('server-timing', '').startswith('app;dur=')
    assert 'private-marker' not in caplog.text and 'private-search' not in caplog.text
    assert 'status=303' in caplog.text


@pytest.fixture
def hosted(pg_store, monkeypatch):
    settings = replace(settings_for(pg_store.config.runtime_root), database_backend='postgres',
                       database_url=pg_store.config.database_url)
    monkeypatch.setattr(StorageConfig, 'from_settings', lambda _: pg_store.config)
    monkeypatch.setattr(entry, 'validate_hosted_environment', lambda: settings)
    app = entry.create_hosted_app()
    app.state.supabase_auth_transport = httpx.MockTransport(provider)
    admin = bootstrap_first_admin(pg_store, issuer=URL + '/auth/v1', subject=UID,
                                  project=ProjectCreate('Android QA', 'android', '', 'android'))
    actor = Actor(UUID(admin['actor_id']), UUID(admin['project_id']), False)
    with bind_case_store(pg_store):
        for name in ('First case', 'Second case'):
            create_case(actor, name, None)
    return app, '/ui/projects/' + admin['project_id']


def test_postgres_recent_cases_page_and_cursor(hosted):
    app, path = hosted

    async def run():
        async with app.router.lifespan_context(app), browser(app) as client:
            assert (await client.post('/ui/login', data=FORM)).status_code == 303
            page = await client.get(path + '/cases')
            assert page.status_code == 200
            assert 'First case' in page.text and 'Second case' in page.text
            store = app.state.open_store()
            try:
                first = store._connection.execute('SELECT min(case_id) FROM automation_cases').fetchone()[0]
            finally:
                store.close()
            more = await client.get(path + '/cases?limit=1&cursor=' + first)
            assert more.status_code == 200
            assert ('First case' in more.text) != ('Second case' in more.text)
    asyncio.run(run())


def test_warm_overview_round_trips_and_immediate_revocation(hosted, pg_store, monkeypatch, caplog):
    import psycopg

    app, path = hosted
    statements = []
    original = psycopg.Connection.execute

    def observed(conn, query, *args, **kwargs):
        statements.append(str(query).strip().split(' ', 1)[0])
        return original(conn, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, 'execute', observed)

    async def run():
        async with app.router.lifespan_context(app), browser(app) as client:
            statements.clear()
            assert (await client.post('/ui/login', data=FORM)).status_code == 303
            # One connection setup/check, a writer transaction, one query and one insert.
            print('login driver commands:', len(statements))
            assert len(statements) <= 11, statements
            assert (await client.get(path + '/overview')).status_code == 200
            statements.clear()
            page = await client.get(path + '/overview?q=never-expose')
            assert page.status_code == 200 and 'Android QA' in page.text
            print('warm overview driver commands:', len(statements))
            assert len(statements) <= 4, statements
            assert not {'BEGIN', 'SAVEPOINT', 'CREATE', 'REVOKE', 'SET'}.intersection(statements)
            assert page.headers['server-timing'].startswith('app;dur=')
            assert 'never-expose' not in caplog.text
            statements.clear()
            projects = await client.get('/ui/projects')
            assert projects.status_code == 200 and 'Android QA' in projects.text
            print('warm project list driver commands:', len(statements))
            assert len(statements) <= 4, statements
            statements.clear()
            cases = await client.get(path + '/cases')
            assert cases.status_code == 200
            print('warm case list driver commands:', len(statements))
            assert len(statements) <= 10, statements
            assert 'Android QA' in cases.text and 'First case' in cases.text
            for suffix, limit in [('settings', 17), ('executions', 6), ('reports', 6), ('suites', 6)]:
                statements.clear()
                response = await client.get(path + '/' + suffix)
                assert response.status_code == 200 and 'Android QA' in response.text
                print('warm', suffix, 'driver commands:', len(statements))
                assert len(statements) <= limit, (suffix, statements)
                assert not {'SAVEPOINT', 'INSERT', 'UPDATE'}.intersection(statements)
            pg_store._connection.execute("UPDATE project_memberships SET revoked_at='now'")
            assert (await client.get(path + '/overview')).status_code == 303
            assert (await client.get(path + '/settings')).status_code == 303
    with caplog.at_level(logging.INFO, logger='uvicorn.error'):
        asyncio.run(run())
    assert 'route=/ui/projects/{project_id}/overview status=200' in caplog.text
    assert path not in caplog.text


def test_hosted_lists_do_not_wait_for_an_unrelated_writer(hosted, pg_store):
    app, path = hosted

    async def run():
        async with app.router.lifespan_context(app), browser(app) as client:
            assert (await client.post('/ui/login', data=FORM)).status_code == 303
            with pg_store.transaction():
                for suffix in ('settings', 'suites', 'executions', 'reports'):
                    response = await client.get(path + '/' + suffix)
                    assert response.status_code == 200 and 'Android QA' in response.text

    asyncio.run(run())


def test_slow_worker_video_bodies_leave_pool_available_for_heartbeat_and_devices(hosted, monkeypatch):
    import threading
    import psycopg

    app, path = hosted
    project = path.rsplit('/', 1)[-1]
    worker_id = str(uuid4())
    api = '/api/v1/projects/' + project
    commands = []
    execute = psycopg.Connection.execute

    def trace(conn, query, *args, **kwargs):
        commands.append((threading.get_ident(), str(query).strip().split(' ', 1)[0]))
        return execute(conn, query, *args, **kwargs)

    async def run():
        async with app.router.lifespan_context(app), browser(app) as client:
            assert (await client.post('/ui/login', data=FORM)).status_code == 303
            monkeypatch.setattr(psycopg.Connection, 'execute', trace)
            loop_thread = threading.get_ident()
            csrf = await client.get('/api/v1/session/csrf')
            issued = await client.post(api + '/worker-enrollment-codes',
                headers={'X-CSRF-Token': csrf.json()['csrf_token'], 'Idempotency-Key': str(uuid4())},
                json={'worker_id': worker_id, 'purpose': 'recording'})
            assert issued.status_code == 201
            exchanged = await client.post('/api/v1/worker/enrollments/exchange',
                headers={'Idempotency-Key': str(uuid4())},
                json={'worker_id': worker_id, 'code': issued.json()['code']})
            assert exchanged.status_code == 201
            auth = {'Authorization': 'Bearer ' + exchanged.json()['token']}
            ready, resume = asyncio.Queue(), asyncio.Event()

            async def chunks():
                await ready.put(True)
                await resume.wait()
                yield json.dumps({'operation': 'poll', 'native_id': 'emulator-5580',
                                  'producer_id': str(uuid4())}).encode()

            polls = [asyncio.create_task(client.post('/api/v1/worker/video', headers=auth,
                                                      content=chunks())) for _ in range(4)]
            try:
                for _ in polls:
                    await asyncio.wait_for(ready.get(), 5)
                beat = await client.post('/api/v1/worker/heartbeats', headers=auth, json={'boot_id': 'test'})
                assert beat.status_code == 200
                inventory = await client.post('/api/v1/worker/inventory',
                    headers={**auth, 'Idempotency-Key': str(uuid4())},
                    json={'project_id': project, 'native_id': 'emulator-5580', 'target_kind': 'android',
                          'state': 'ready', 'geometry': '720x1600@0', 'display_name': 'Test AVD',
                          'observed_at': datetime.now(timezone.utc).isoformat()})
                assert inventory.status_code == 200
                claim = await client.post('/api/v1/worker/claims', json={'boot_id': 'test'},
                                          headers={**auth, 'Idempotency-Key': str(uuid4())})
                assert claim.status_code == 204
                before = len(commands)
                devices = await client.get(api + '/resources')
                list_commands = [verb for _, verb in commands[before:]]
                device = devices.json()['resources'][0]
                assert device['can_execute'] is True
                before = len(commands)
                preview = await client.get('/api/v1/resources/' + device['resource_id'] + '/preview',
                                           params={'project_id': project})
                preview_commands = [verb for _, verb in commands[before:]]
                assert preview.status_code == 200 and preview.json()['reason'] == 'unobserved'
                before = len(commands)
                page = await client.get(path + '/environments')
                page_commands = [verb for _, verb in commands[before:]]
                assert page.status_code == 200 and 'Test AVD' in page.text
            finally:
                resume.set()
                results = await asyncio.gather(*polls)
            assert all(response.status_code == 200 for response in results)
            assert commands and not any(thread == loop_thread for thread, _ in commands)
            assert len(list_commands) <= 5, list_commands
            assert not {'BEGIN', 'SAVEPOINT', 'UPDATE'}.intersection(list_commands)
            assert len(page_commands) <= 8, page_commands
            assert len(preview_commands) <= 5, preview_commands

    asyncio.run(run())


def test_hosted_pool_returns_clean_connections_and_closes(hosted):
    app, _ = hosted

    async def run():
        async with app.router.lifespan_context(app):
            first = app.state.open_store()
            raw = first._connection.raw
            try:
                first._connection.execute('BEGIN')
                first._connection.execute("INSERT INTO project_rows(project_id,name) VALUES('test','rollback')")
            finally:
                first.close()
            assert not raw.closed
            second = app.state.open_store()
            try:
                assert second._connection.raw is raw
                assert second._connection.execute('SELECT count(*) FROM project_rows').fetchone() == (0,)
            finally:
                second.close()
        assert raw.closed
    asyncio.run(run())


def test_pool_replaces_closed_socket_and_preserves_schema(hosted, pg_store):
    app, _ = hosted

    async def run():
        async with app.router.lifespan_context(app):
            first = app.state.open_store()
            old_socket = first._connection.raw
            first.close()
            old_socket.close()
            second = app.state.open_store()
            try:
                assert second._connection.raw is not old_socket
                assert second._connection.execute("SELECT current_schema()").fetchone()[0] == pg_store.config.database_schema
                assert second._connection.execute("SELECT name FROM projects").fetchall() == [('Android QA',)]
            finally:
                second.close()
    asyncio.run(run())


def test_postgres_recent_sort_real_dates_before_unrun(hosted, pg_store):
    from uuid import uuid4
    from aiqa.contracts.cases import CaseDefinition, CaseRevisionInput, CaseSettings, PathPolicy
    from aiqa.domain.catalog import bind_catalog_actor, bind_catalog_store, list_cases
    from aiqa.domain.versions import save_case_revision
    from aiqa.store.models import CaseListQuery

    db = pg_store._connection
    project, actor_id = db.execute('SELECT project_id, actor_id FROM projects').fetchone()
    actor = Actor(UUID(actor_id), UUID(project), False)
    names = ['Old', 'New']
    with bind_case_store(pg_store):
        for name, stamp in zip(names, ['2026-04-10T09:00:00+09:00', '2026-04-10T01:00:00Z']):
            case = create_case(actor, name, None)
            revision = CaseRevisionInput(
                CaseDefinition(name, name, (), {}, {}, (), (), PathPolicy()), CaseSettings('android'))
            version = save_case_revision(actor, case.case_id, revision, None)
            timestamps = [stamp]
            if name == 'New':
                # Lexically greater, but actually half an hour earlier than 01:00 UTC.
                timestamps.append('2026-04-10T09:30:00+09:00')
            for requested in timestamps:
                execution = str(uuid4())
                db.execute("""INSERT INTO executions(project_id,execution_id,name,purpose,source,scope_requested_at)
                              VALUES(?,?,?,'trial','single',?)""", (project, execution, name, requested))
                db.execute("""INSERT INTO case_runs(project_id,execution_id,case_run_id,case_id,case_version_id,purpose,requested_at)
                              VALUES(?,?,?,?,?,'trial',?)""",
                           (project, execution, str(uuid4()), str(case.case_id), str(version.id), requested))
    with bind_catalog_actor(actor), bind_catalog_store(pg_store):
        query = CaseListQuery(project_id=UUID(project), sort='recent', limit=1)
        first = list_cases(query)
        second = list_cases(replace(query, cursor=first.next_cursor))
        third = list_cases(replace(query, cursor=second.next_cursor))
        assert first.items[0].name == 'New'
        assert first.items[0].latest_run_at == '2026-04-10T01:00:00Z'
        assert second.items[0].name == 'Old'
        assert third.items[0].latest_run_at is None
