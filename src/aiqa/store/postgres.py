"""Postgres port for the bounded SQL surface of the existing domain store.

The management writer fence deliberately preserves SQLite's single-writer
ordering across API processes. Failed statements have their own savepoint so
existing domain conflict handlers can keep querying inside an outer transaction.
"""
from __future__ import annotations

import re
import hashlib
import json
import sqlite3
from urllib.parse import parse_qs, urlparse

from aiqa.store.database import StorageError

_TOKENS = re.compile(r"('(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*(?:\n|$)|/\*[\s\S]*?\*/)")
_WRITER_LOCK = 668946210735
_SCHEMA = re.compile(r'aiqa(?:_[a-z0-9_]{1,54})?')


def translate_sql(sql: str, *, parameterized: bool = True) -> str:
    parts = _TOKENS.split(sql)
    ignore = False
    for index in range(0, len(parts), 2):
        part = parts[index]
        if re.search(r'\bINSERT\s+OR\s+IGNORE\b', part, re.I):
            ignore = True
            part = re.sub(r'\bINSERT\s+OR\s+IGNORE\b', 'INSERT', part, flags=re.I)
        part = re.sub(r'\bIFNULL\s*(?=\()', 'COALESCE', part, flags=re.I)
        part = re.sub(r'\bjson_extract\s*(?=\()', 'aiqa_json_extract', part, flags=re.I)
        part = re.sub(r'\bLIKE\b', 'ILIKE', part, flags=re.I)
        # PostgreSQL cannot infer an unknown parameter used only in IS NULL.
        # This cast affects presence checks only, not the typed comparison copy.
        part = re.sub(r'\?(\s+IS\s+(?:NOT\s+)?NULL\b)', r'CAST(? AS TEXT)\1', part, flags=re.I)
        if parameterized:
            part = part.replace('%', '%%').replace('?', '%s')
        parts[index] = part
    if parameterized:
        for index in range(1, len(parts), 2):
            # psycopg scans % placeholders even inside SQL literals.
            parts[index] = parts[index].replace('%', '%%')
    result = ''.join(parts)
    if ignore:
        result = result.rstrip().rstrip(';') + ' ON CONFLICT DO NOTHING'
    return result


def _validated_url(url):
    try:
        parsed = urlparse(url) if type(url) is str else None
        if parsed is None or parsed.scheme not in {'postgres', 'postgresql'} or not parsed.hostname or not parsed.path.strip('/'):
            return None
        query = parse_qs(parsed.query)
        mode = query.get('sslmode', ['require'])
        if len(mode) != 1:
            return None
        if mode[0] not in {'require', 'verify-ca', 'verify-full'}:
            if not (parsed.hostname in {'127.0.0.1', 'localhost'} and mode == ['disable']):
                return None
        return url
    except (ValueError, TypeError):
        return None


def _connection_options(config):
    url = _validated_url(config.database_url)
    if url is None or not _SCHEMA.fullmatch(config.database_schema):
        raise StorageError('valid AIQA_DATABASE_URL and private database schema are required')
    kwargs = {'autocommit': True, 'connect_timeout': 10, 'prepare_threshold': None}
    if 'sslmode=' not in url:
        kwargs['sslmode'] = 'require'
    return url, kwargs


def connect_postgres(config):
    url, kwargs = _connection_options(config)
    try:
        import psycopg
    except ImportError:
        raise StorageError('install the hosted extra for Postgres support') from None
    raw = None
    try:
        raw = psycopg.connect(url, **kwargs)
        _configure(raw, config.database_schema)
    except psycopg.Error:
        if raw is not None:
            raw.close()
    if raw is None or raw.closed:
        raise StorageError('Postgres connection is unavailable')
    return PostgresConnection(raw)


def _configure(raw, schema):
    # No query parameters. psycopg sends these constant session settings together.
    raw.execute(f'SET search_path TO "{schema}", pg_catalog; '
                "SET lock_timeout='10s'; SET statement_timeout='60s'")


class HostedPool:
    """One bounded pool per validated hosted lifespan, never shared across apps."""

    def __init__(self, config, revision):
        from psycopg_pool import ConnectionPool

        url, kwargs = _connection_options(config)
        self.revision = revision
        self.config = config
        self._pool = ConnectionPool(
            url, kwargs=kwargs, min_size=0, max_size=4, max_waiting=16,
            timeout=10, max_idle=120, open=False, name='aiqa-hosted',
            configure=lambda raw: _configure(raw, config.database_schema),
            check=ConnectionPool.check_connection,
        )
        self._pool.open()

    def acquire(self, config):
        import psycopg
        if config is not self.config:
            raise StorageError('Postgres pool configuration mismatch')
        try:
            return PostgresConnection(self._pool.getconn(), self)
        except psycopg.Error:
            raise StorageError('Postgres connection is unavailable') from None

    def release(self, raw):
        self._pool.putconn(raw)

    def close(self):
        self._pool.close()


class PostgresConnection:
    dialect = 'postgres'

    def __init__(self, raw, pool=None):
        self.raw = raw
        self.pool = pool
        self._statement = 0
        self.recover_statements = True

    @property
    def in_transaction(self):
        from psycopg.pq import TransactionStatus
        return self.raw.info.transaction_status in {TransactionStatus.INTRANS, TransactionStatus.INERROR}

    def execute(self, sql, params=()):
        import psycopg
        command = sql.strip().upper()
        if command == 'BEGIN IMMEDIATE':
            self.raw.execute('BEGIN')
            try:
                return self.raw.execute('SELECT pg_advisory_xact_lock(%s)', (_WRITER_LOCK,))
            except psycopg.Error:
                self.raw.execute('ROLLBACK')
                raise sqlite3.OperationalError('database writer is unavailable') from None
        control = bool(re.match(r'^(BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE)\b', command))
        guarded = self.recover_statements and self.in_transaction and not control
        self._statement += 1
        savepoint = 'aiqa_stmt_' + str(self._statement)
        if guarded:
            self.raw.execute('SAVEPOINT ' + savepoint)
        error = None
        result = None
        try:
            result = self.raw.execute(translate_sql(sql, parameterized=bool(params)), params or None)
        except psycopg.IntegrityError:
            error = sqlite3.IntegrityError('database constraint rejected the mutation')
        except psycopg.Error:
            error = sqlite3.OperationalError('database operation is unavailable')
        if guarded:
            if error is not None:
                self.raw.execute('ROLLBACK TO SAVEPOINT ' + savepoint)
            self.raw.execute('RELEASE SAVEPOINT ' + savepoint)
        if error is not None:
            raise error
        return result

    def close(self):
        if self.pool is None:
            self.raw.close()
        elif self.raw is not None:
            raw, self.raw = self.raw, None
            self.pool.release(raw)

    def executemany(self, sql, rows):
        import psycopg
        self._statement += 1
        savepoint = 'aiqa_batch_' + str(self._statement)
        guarded = self.in_transaction
        if guarded:
            self.raw.execute('SAVEPOINT ' + savepoint)
        cursor = self.raw.cursor()
        error = None
        try:
            cursor.executemany(translate_sql(sql), rows)
        except psycopg.IntegrityError:
            error = sqlite3.IntegrityError('database constraint rejected the batch')
        except psycopg.Error:
            error = sqlite3.OperationalError('database batch is unavailable')
        if guarded:
            if error is not None:
                self.raw.execute('ROLLBACK TO SAVEPOINT ' + savepoint)
            self.raw.execute('RELEASE SAVEPOINT ' + savepoint)
        if error is not None:
            cursor.close()
            raise error
        return cursor


def _guard_digest(raw, schema, manifest):
    guards = raw.execute('''SELECT t.tgname,t.tgenabled,pg_get_triggerdef(t.oid,true)
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND NOT t.tgisinternal ORDER BY t.tgname''', (schema,)).fetchall()
    if ([row[0] for row in guards] != sorted(manifest['triggers'])
            or any(row[1] not in {'O', 'A'} for row in guards)):
        raise StorageError('Postgres guards differ; an explicit migration is required')
    functions = raw.execute('''SELECT p.proname,pg_get_functiondef(p.oid)
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname=%s AND p.proname LIKE 'aiqa_%%' ORDER BY p.proname''', (schema,)).fetchall()
    return hashlib.sha256(json.dumps([guards, functions], ensure_ascii=True).encode()).hexdigest()


_BASE_0054 = (
    "446e7bf7c58573f9d272bcfdedfda001a2f9876bf91058a38e64debb77eb997e",
    "0f505c22f03babb423e4ef25ed7e23a7a9a80cee6c7a7bfc38d33f844c1077d9",
)


_BASE_0055 = (
    "bde6cbc494fdd9b1b77ff415736c8a9d62213576f20a8d12ccde55046e7aa70f",
    "c13c11ff95b8f4f9e8969ca91d0d3f07621cced4ef3f7cb5371970eef83b3980",
)


_BASE_0056 = (
    "d6823342f29d108a53994d14e698a9bdbf23818b6580334178390f432fa22de7",
    "4d6afe04fdb6b97e17fc6c81641be2dc1b2be1c6e559c68d322c28e4d46e5cbf",
)


_BASE_0057 = (
    "edc97cb158cb1c720df5534d5e538d4c0552434862fa0c59508dc5c35c82d56c",
    "b6a4d5b7d054397dd243e936ee0abd5f7b9cb550263444768c0a9ea4f3f6ae83",
)


_BASE_0058 = (
    "fd7dc4ce76fc582115e6148517a59f534f0bd66633361674b57419a3eaac2e35",
    "7620adca15f351e7b7277a2422afb2c2111c90829b03e13cf63de5b49b5818d3",
)


_BASE_0059 = (
    "37e3f43e72253209bfd130fbdf28d547afa3cb4bd96b54057d3637fe36106434",
    "f9f8859cb640897101bf70e79f084a14aa2578c91acf1fbf30617bbb4e04787e",
)


def _upgrade_known_schema(raw, schema, manifest, installed, previous_guard):
    """Allow only additive migrations from a known, intact installation."""
    from aiqa.store.postgres_schema import render_schema, schema_statements

    names = ('pr_features', 'pr_candidates')
    if installed != _BASE_0059:
        names += ('ci_runs',)
    if installed not in (_BASE_0058, _BASE_0059):
        names += ('app_build_identities',)
    if installed not in (_BASE_0057, _BASE_0058, _BASE_0059):
        names += ('ai_controls', 'ai_call_audit')
    if installed in (_BASE_0054, _BASE_0055):
        names += ('step_template_versions', 'step_template_uses')
    if installed == _BASE_0054:
        names += ('check_reviews',)
    prefixes = tuple(prefix + name + suffix for name in names for prefix,suffix in (
        ('CREATE TABLE ', ' ('), ('ALTER TABLE ', ' '),
        ('CREATE FUNCTION aiqa_guard_', '_no_'), ('CREATE TRIGGER ', '_no_')))
    if installed != _BASE_0059:
        prefixes += ('CREATE INDEX ci_runs_',)
    if installed not in (_BASE_0057, _BASE_0058, _BASE_0059):
        prefixes += ('CREATE INDEX ai_call_audit_',)
    old, additions = [], []
    for statement in schema_statements():
        (additions if statement.startswith(prefixes) else old).append(statement)
    previous = {'triggers': [t for t in manifest['triggers'] if not t.startswith(tuple(n+'_no_' for n in names))]}
    if (manifest['migration_head'] != '0060_pr_features'
            or len(additions) != 4 + {_BASE_0054: 32, _BASE_0055: 25, _BASE_0056: 12, _BASE_0057: 6, _BASE_0058: 4, _BASE_0059: 0}[installed]
            or hashlib.sha256(render_schema(old).encode()).hexdigest() != installed[1]
            or previous_guard != _guard_digest(raw, schema, previous)):
        raise StorageError('Postgres schema differs; cannot apply additive migrations')
    for statement in additions:
        raw.execute(statement)
    if installed == _BASE_0054:
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', ('0055_check_reviews',))
    if installed in (_BASE_0054, _BASE_0055):
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', ('0056_step_templates',))
    if installed not in (_BASE_0057, _BASE_0058, _BASE_0059):
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', ('0057_ai_safety',))
    if installed not in (_BASE_0058, _BASE_0059):
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', ('0058_apk_identity',))
    if installed != _BASE_0059:
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', ('0059_ci_runs',))
    raw.execute('UPDATE aiqa_schema_version SET source_hash=%s,rendered_hash=%s,guard_hash=%s WHERE version=1',
                (manifest['source_sha256'], manifest['rendered_sha256'], _guard_digest(raw, schema, manifest)))
    raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)',
                (manifest['migration_head'],))


def migrate_postgres(store) -> str:
    from aiqa.store.postgres_schema import load_manifest, schema_statements

    manifest = load_manifest()
    schema = store.config.database_schema
    with store.transaction() as connection:
        raw = connection.raw
        raw.execute('CREATE SCHEMA IF NOT EXISTS "' + schema + '"')
        raw.execute('REVOKE ALL ON SCHEMA "' + schema + '" FROM PUBLIC')
        exists = raw.execute('SELECT to_regclass(%s)', (schema + '.aiqa_schema_version',)).fetchone()[0]
        if exists is not None:
            columns = {r[0] for r in raw.execute('''SELECT column_name FROM information_schema.columns
                WHERE table_schema=%s AND table_name='aiqa_schema_version' ''', (schema,)).fetchall()}
            if not {'source_hash', 'rendered_hash', 'guard_hash'} <= columns:
                raise StorageError('Postgres schema metadata requires an explicit migration')
            row = raw.execute('SELECT source_hash,rendered_hash,guard_hash FROM aiqa_schema_version WHERE version=1').fetchone()
            if row and tuple(row[:2]) in (_BASE_0054, _BASE_0055, _BASE_0056, _BASE_0057, _BASE_0058, _BASE_0059) and manifest['migration_head'] == '0060_pr_features':
                _upgrade_known_schema(raw, schema, manifest, tuple(row[:2]), row[2])
                return manifest['migration_head']
            if (row is None or tuple(row[:2]) != (manifest['source_sha256'], manifest['rendered_sha256'])
                    or row[2] != _guard_digest(raw, schema, manifest)):
                raise StorageError('Postgres schema differs; an explicit migration is required')
            return manifest['migration_head']
        for sql in schema_statements():
            raw.execute(sql)
        raw.execute('CREATE TABLE aiqa_schema_version(version INTEGER PRIMARY KEY,source_hash TEXT NOT NULL,rendered_hash TEXT NOT NULL,guard_hash TEXT NOT NULL)')
        raw.execute('INSERT INTO aiqa_schema_version VALUES(1,%s,%s,%s)',
            (manifest['source_sha256'], manifest['rendered_sha256'], _guard_digest(raw, schema, manifest)))
        raw.execute('INSERT INTO schema_migrations(id,applied_at) VALUES(%s,clock_timestamp()::text)', (manifest['migration_head'],))
    return manifest['migration_head']
