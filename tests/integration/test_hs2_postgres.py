"""Postgres dialect and real temporary-server contracts; no cloud credentials."""
import os
import sqlite3
from dataclasses import replace
from uuid import uuid4

import pytest

from aiqa.config import SettingsError, load_settings
from aiqa.store.database import StorageConfig, migrate_store, open_store


def test_hosted_defaults_to_postgres_and_no_sqlite_fallback(tmp_path):
    settings = load_settings({'AIQA_PROFILE': 'hosted', 'AIQA_PUBLIC_ORIGIN': 'https://qa.example',
        'AIQA_TRUSTED_PROXIES': '127.0.0.1', 'AIQA_RUNTIME_ROOT': str(tmp_path)})
    assert settings.database_backend == 'postgres'
    config = StorageConfig.from_settings(settings)
    with pytest.raises(ValueError):
        open_store(config)
    assert not config.database_path.exists()


def test_database_url_is_server_only_and_validated_without_echo(tmp_path):
    raw = 'postgresql://user:synthetic-password@db.example/qa?sslmode=require'
    settings = load_settings({'AIQA_PROFILE': 'hosted', 'AIQA_PUBLIC_ORIGIN': 'https://qa.example',
        'AIQA_TRUSTED_PROXIES': '127.0.0.1', 'AIQA_RUNTIME_ROOT': str(tmp_path), 'AIQA_DATABASE_URL': raw})
    assert 'synthetic-password' not in repr(settings)
    assert 'synthetic-password' not in repr(StorageConfig.from_settings(settings))
    with pytest.raises(SettingsError) as exc:
        load_settings({'AIQA_RUNTIME_ROOT': str(tmp_path), 'AIQA_DATABASE_BACKEND': 'unknown-secret-marker'})
    assert 'unknown-secret-marker' not in str(exc.value)


@pytest.mark.parametrize('source,expected', [
    ("SELECT '?' AS literal, ? AS value", "SELECT '?' AS literal, %s AS value"),
    ("SELECT '100%' WHERE name LIKE '%' || ? || '%'", "SELECT '100%%' WHERE name ILIKE '%%' || %s || '%%'"),
    ("INSERT OR IGNORE INTO jobs(a) VALUES(?)", "INSERT INTO jobs(a) VALUES(%s) ON CONFLICT DO NOTHING"),
    ("SELECT IFNULL(name,'?'), json_extract(body,'$.name') FROM x WHERE id=?", "SELECT COALESCE(name,'?'), aiqa_json_extract(body,'$.name') FROM x WHERE id=%s"),
    ("SELECT ? -- literal ?\n", "SELECT %s -- literal ?\n"),
    ("SELECT id FROM x WHERE (? IS NULL OR id=?)", "SELECT id FROM x WHERE (CAST(%s AS TEXT) IS NULL OR id=%s)"),
])
def test_sql_translation_preserves_literals_and_binding(source, expected):
    from aiqa.store.postgres import translate_sql
    assert translate_sql(source) == expected


@pytest.fixture
def pg_store(tmp_path):
    url = os.environ.get('AIQA_TEST_POSTGRES_URL')
    if not url:
        pytest.skip('set AIQA_TEST_POSTGRES_URL to the isolated loopback test server')
    from urllib.parse import urlparse
    assert urlparse(url).hostname in {'127.0.0.1', 'localhost'}, 'only isolated loopback server allowed'
    settings = load_settings({'AIQA_RUNTIME_ROOT': str(tmp_path), 'AIQA_DATABASE_BACKEND': 'postgres',
        'AIQA_DATABASE_URL': url})
    config = replace(StorageConfig.from_settings(settings), database_schema='aiqa_test_' + uuid4().hex)
    store = open_store(config)
    migrate_store(store)
    yield store
    raw = store._connection.raw
    # Only this fixture's generated schema is removed; never reset the database.
    assert config.database_schema.startswith('aiqa_test_')
    raw.execute('DROP SCHEMA "' + config.database_schema + '" CASCADE')
    store.close()


def test_real_postgres_project_case_constraints_and_statement_recovery(pg_store):
    from aiqa.domain.projects import bind_store, create_project
    from aiqa.domain.versions import bind_case_store, create_case
    from aiqa.store.models import Actor, ProjectCreate
    store = pg_store
    actor = Actor(uuid4(), None, True)
    with bind_store(store):
        project = create_project(actor, ProjectCreate('Postgres', 'pg', 'fixture', 'android'))
    with bind_case_store(store):
        case = create_case(Actor(actor.actor_id, project.project_id, True), 'Recording', None)
    with store.transaction() as con:
        assert con.execute('SELECT name FROM automation_cases WHERE case_id=?', (str(case.case_id),)).fetchone()[0] == 'Recording'
        with pytest.raises(sqlite3.IntegrityError):
            con.execute('INSERT INTO projects(project_id,key,name,description,target,created_at,actor_id,actor_is_local_owner) VALUES(?,?,?,?,?,?,?,?)',
                        (str(uuid4()), 'pg', 'duplicate', '', 'web', 'now', str(actor.actor_id), 1))
        assert con.execute('SELECT count(*) FROM projects').fetchone()[0] == 1
    assert migrate_store(store).id == '0060_pr_features'


@pytest.mark.parametrize("base", ["0054_execution_exclusions", "0055_check_reviews", "0056_step_templates", "0057_ai_safety", "0058_apk_identity", "0059_ci_runs"])
def test_upgrade_preserves_existing_data(pg_store, monkeypatch, base):
    from aiqa.store import postgres_schema as schema
    from aiqa.store.postgres import _BASE_0054, _BASE_0055, _BASE_0056, _BASE_0057, _BASE_0058, _BASE_0059
    config = replace(pg_store.config, database_schema='aiqa_test_' + uuid4().hex)
    store = open_store(config)
    hashes = {'0054': _BASE_0054, '0055': _BASE_0055, '0056': _BASE_0056, '0057': _BASE_0057, '0058': _BASE_0058, '0059': _BASE_0059}[base[:4]]
    omit = ['pr_features', 'pr_candidates']
    if base[:4] < '0059':
        omit.append('ci_runs')
    if base[:4] < '0058':
        omit.append('app_build_identities')
    if base[:4] < '0057':
        omit.extend(['ai_controls', 'ai_call_audit'])
    if base[:4] < '0056':
        omit.append('step_template_')
    if base[:4] < '0055':
        omit.append('check_reviews')
    statements = [s for s in schema.schema_statements() if not any(name in s for name in omit)]
    old = schema.load_manifest()
    old.update(migration_head=base, source_sha256=hashes[0], rendered_sha256=hashes[1],
               triggers=[t for t in old['triggers'] if not any(name in t for name in omit)])
    try:
        with monkeypatch.context() as patch:
            patch.setattr(schema, 'schema_statements', lambda: statements)
            patch.setattr(schema, 'load_manifest', lambda: old)
            assert migrate_store(store).id == base
        with store.transaction() as c:
            c.execute("INSERT INTO project_rows(project_id,name) VALUES('before','retained')")
        for _ in range(2):
            assert migrate_store(store).id == '0060_pr_features'
        with store.transaction() as c:
            assert c.execute("SELECT name FROM project_rows WHERE project_id='before'").fetchone()[0] == 'retained'
            assert c.execute("SELECT COUNT(*) FROM ai_call_audit").fetchone()[0] == 0
            assert c.execute("SELECT COUNT(*) FROM ai_controls").fetchone()[0] == 0
            assert c.execute("SELECT COUNT(*) FROM check_reviews").fetchone()[0] == 0
            assert c.execute("SELECT COUNT(*) FROM step_template_versions").fetchone()[0] == 0
    finally:
        assert config.database_schema.startswith('aiqa_test_')
        store._connection.raw.execute('DROP SCHEMA "' + config.database_schema + '" CASCADE')
        store.close()


def test_parallel_dispatch_safety_across_postgres_connections(pg_store):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from aiqa.domain.projects import bind_store, create_project
    from aiqa.store.models import Actor, ProjectCreate
    from aiqa.models.broker import ModelRequestDenied
    from aiqa.models import safety

    owner = Actor(uuid4(), None, True)
    with bind_store(pg_store):
        project = create_project(owner, ProjectCreate("AI", "safety", "test", "android")).project_id
    with pg_store.transaction() as db:
        db.execute("""INSERT INTO project_memberships(project_id,actor_id,role,created_at)
                      VALUES(?,?,?,?)""", (str(project), str(owner.actor_id), "admin", "2026-01-01"))

    def dispatch(_):
        store = open_store(replace(pg_store.config, hosted=True))
        try:
            req = SimpleNamespace(call_id=uuid4(), role="verification")
            audit = safety.DispatchAudit(store, project, owner.actor_id, req, "mock")
            audit.start()
            audit.finish(SimpleNamespace(actual_model="mock"))
            return "success"
        except ModelRequestDenied as exc:
            return exc.reason
        finally:
            store.close()

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert list(workers.map(dispatch, range(2))) == ["success", "success"]
    with pg_store.transaction() as db:
        assert safety.set_paused(db, project, owner.actor_id, 0, True)
    assert dispatch(0) == "ai_paused"
    with pg_store.transaction() as db:
        assert safety.dashboard(db, project)["paused"]
        assert safety.set_paused(db, project, owner.actor_id, 1, False)
        db.execute("DELETE FROM project_memberships WHERE project_id=?", (str(project),))
    assert dispatch(0) == "ai_permission"


def test_real_postgres_rollback_and_writer_serialization(pg_store):
    from concurrent.futures import ThreadPoolExecutor
    store = pg_store
    with store.transaction() as con:
        con.execute('INSERT INTO project_rows VALUES(?,?)', ('p', '0'))
    def increment(_):
        other = open_store(store.config)
        try:
            with other.transaction() as con:
                value = int(con.execute('SELECT name FROM project_rows WHERE project_id=?', ('p',)).fetchone()[0])
                con.execute('UPDATE project_rows SET name=? WHERE project_id=?', (str(value+1), 'p'))
        finally:
            other.close()
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(increment, range(8)))
    assert store._connection.execute('SELECT name FROM project_rows').fetchone()[0] == '8'
    with pytest.raises(RuntimeError):
        with store.transaction() as con:
            con.execute('UPDATE project_rows SET name=?', ('discard',))
            raise RuntimeError('rollback')
    assert store._connection.execute('SELECT name FROM project_rows').fetchone()[0] == '8'


def test_read_transaction_does_not_hold_writer_fence_and_has_stable_snapshot(pg_store):
    from concurrent.futures import ThreadPoolExecutor
    store = pg_store
    with store.transaction() as con:
        con.execute('INSERT INTO project_rows VALUES(?,?)', ('p', 'before'))
    def write():
        other = open_store(store.config)
        try:
            with other.transaction() as con:
                con.execute('UPDATE project_rows SET name=?', ('after',))
        finally:
            other.close()
    with store.read_transaction() as con:
        assert con.execute('SELECT name FROM project_rows').fetchone()[0] == 'before'
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(write).result(timeout=5)
        assert con.execute('SELECT name FROM project_rows').fetchone()[0] == 'before'
        with pytest.raises(sqlite3.OperationalError):
            con.execute('UPDATE project_rows SET name=?', ('forbidden',))
    assert store._connection.execute('SELECT name FROM project_rows').fetchone()[0] == 'after'
