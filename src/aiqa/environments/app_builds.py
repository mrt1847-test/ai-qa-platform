"""APK registration and explicit install/reset preparation.

Metadata tools may read a file. The APK itself is never executed here.
Install/reset run only through an approved driver call with an explicit policy.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import re
import shutil
import sqlite3
import subprocess
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from uuid import UUID, uuid4

from aiqa.contracts.jobs import JobReceipt
from aiqa.environments.usb_android import _SERIAL
from aiqa.store.artifacts import (
    APK_BYTE_LIMIT,
    ArtifactRejected,
    content_hash,
    open_durable,
    publish_durable,
    within_apk_budget,
)

code_executions = 0
_known: dict[tuple[str, str], tuple[JobReceipt, AppBuildView]] = {}

_MUTATING = frozenset({"install_if_needed", "force_reinstall", "clear"})
_POLICIES = frozenset({"use_installed", "install_if_needed", "force_reinstall", "clear"})


def apk_digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= APK_BYTE_LIMIT:
        raise OSError("invalid APK file")
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


class ApkRejected(ValueError):
    """The upload is not one inspectable APK."""


class AppInstallBlocked(ValueError):
    """Install/reset was refused before any device mutation."""


@dataclass(frozen=True, slots=True)
class ApkInspectionSpec:
    project_id: UUID
    filename: str
    body: bytes
    declared_length: int
    project_total: int = 0
    registered_by: str | None = None


@dataclass(frozen=True, slots=True)
class AppBuildView:
    build_id: UUID
    filename: str
    package_name: str | None
    version_name: str | None
    min_sdk: str | None
    abi: str | None
    signature_status: str
    ready: bool
    content_hash: str
    byte_length: int = 0
    created_at: str = ""
    version_code: str | None = None
    signer_sha256: str | None = None
    registered_by: str | None = None


@dataclass(frozen=True, slots=True)
class AppPreparationSpec:
    project_id: UUID
    resource_id: UUID
    build_id: UUID
    content_hash: str
    serial: str
    policy: str
    confirmed: bool = False
    # RX-75: locally spooled, hash-verified APK for a real driver. Fixture drivers ignore it.
    apk_path: Path | None = None


@dataclass(frozen=True, slots=True)
class AppPreparationResult:
    ready: bool
    state: str
    reason: str
    install_calls: int
    reset_calls: int
    observed_at: str
    package: str | None
    content_hash: str | None
    qa: None = None


@dataclass
class FixtureInstallDriver:
    """Test/fixture driver. Mutations require approved=True."""

    installed: set[str] = field(default_factory=set)
    install_calls: int = 0
    reset_calls: int = 0
    unapproved_mutations: int = 0
    fail_install: bool = False

    def install(
        self,
        *,
        package: str,
        digest: str,
        serial: str,
        approved: bool,
        apk_path: Path | None = None,
    ) -> str:
        del digest, serial, apk_path
        if not approved:
            self.unapproved_mutations += 1
            raise AppInstallBlocked("unapproved mutation")
        self.install_calls += 1
        if self.fail_install:
            return "install_failed"
        self.installed.add(package)
        return "installed"

    def clear(self, *, package: str, serial: str, approved: bool) -> str:
        del serial
        if not approved:
            self.unapproved_mutations += 1
            raise AppInstallBlocked("unapproved mutation")
        self.reset_calls += 1
        self.installed.discard(package)
        return "cleared"


_PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_ADB_TIMEOUT = 120.0
_ADB_QUERY_TIMEOUT = 15.0
AdbRunner = Callable[..., "subprocess.CompletedProcess[bytes]"]


def _run_adb(argv: Sequence[str], timeout: float = _ADB_TIMEOUT) -> subprocess.CompletedProcess:
    """Run one adb argv without a shell. Output is captured; the deadline is enforced."""

    return subprocess.run(
        list(argv),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        shell=False,
        timeout=timeout,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


@dataclass
class AdbInstallDriver:
    """Real ADB install/clear port (RX-75). Duck-type compatible with ``FixtureInstallDriver``.

    Every mutation needs ``approved=True``, the enrolled serial, a valid explicit adb path, and
    (for install) a spooled APK whose bytes still hash to the pinned digest. Anything else fails
    closed with a status string and no adb call. ``install_calls``/``reset_calls`` count only
    mutating adb invocations that were actually started.
    """

    adb_path: Path | str | None
    expected_serial: str
    run: AdbRunner | None = None
    installed: set[str] = field(default_factory=set)
    install_calls: int = 0
    reset_calls: int = 0
    unapproved_mutations: int = 0
    install_timeout: float = _ADB_TIMEOUT
    command_timeout: float = _ADB_QUERY_TIMEOUT

    def install(
        self,
        *,
        package: str,
        digest: str,
        serial: str,
        approved: bool,
        apk_path: Path | None = None,
    ) -> str:
        if not approved:
            self.unapproved_mutations += 1
            raise AppInstallBlocked("unapproved mutation")
        if not self._serial_ok(serial):
            return "serial_mismatch"
        if not self._package_ok(package):
            return "install_failed"
        adb = self._adb()
        if adb is None:
            return "install_failed"
        if not isinstance(apk_path, Path) or not apk_path.is_file():
            return "apk_missing"
        try:
            size = apk_path.stat().st_size
            if size <= 0 or size > APK_BYTE_LIMIT:
                return "apk_missing"
            file_digest = apk_digest(apk_path)
        except OSError:
            return "apk_missing"
        if type(digest) is not str or file_digest != digest:
            return "digest_mismatch"
        self.install_calls += 1
        completed = self._invoke(adb, serial, ("install", "-r", str(apk_path)), self.install_timeout)
        if not _adb_success(completed):
            self.installed.discard(package)
            return "install_failed"
        if not self._confirm_installed(adb, serial, package):
            self.installed.discard(package)
            return "install_failed"
        self.installed.add(package)
        return "installed"

    def clear(self, *, package: str, serial: str, approved: bool) -> str:
        if not approved:
            self.unapproved_mutations += 1
            raise AppInstallBlocked("unapproved mutation")
        if not self._serial_ok(serial):
            return "serial_mismatch"
        if not self._package_ok(package):
            return "clear_failed"
        adb = self._adb()
        if adb is None:
            return "clear_failed"
        self.reset_calls += 1
        completed = self._invoke(adb, serial, ("shell", "pm", "clear", package), self.command_timeout)
        if not _adb_success(completed):
            return "clear_failed"
        self.installed.discard(package)
        return "cleared"

    def observe_installed(self, *, package: str, serial: str) -> bool | None:
        """Distinguish an unreadable device from a missing package."""

        if not self._serial_ok(serial) or not self._package_ok(package):
            self.installed.discard(package)
            return None
        adb = self._adb()
        if adb is None:
            self.installed.discard(package)
            return None
        present = self._confirm_installed(adb, serial, package)
        if present:
            self.installed.add(package)
        else:
            self.installed.discard(package)
        return present

    def verify_build(self, package: str, serial: str, digest: str, version_code: str | None = None) -> str:
        """Require a single installed APK. Never pass arbitrary pm output to the device shell."""
        adb = self._adb()
        if not adb or not self._serial_ok(serial) or not self._package_ok(package):
            return "build_unverified"

        def query(*args: str) -> str:
            response = self._invoke(adb, serial, ("shell", *args), self.command_timeout)
            if response is None or response.returncode:
                return ""
            return (response.stdout or b"").decode("utf-8", "replace").strip()

        path = query("pm", "path", package)
        if not re.fullmatch(r"package:/data/app/(?:[A-Za-z0-9_+=.~\-]+/)+base\.apk", path) or "/../" in path:
            return "build_unverified"
        if version_code:
            codes = re.findall(r"(?m)^\s*versionCode=(\d+)\b", query("dumpsys", "package", package))
            if len(codes) != 1:
                return "build_unverified"
            if codes[0] != version_code:
                return "build_mismatch"
        file = path.removeprefix("package:")
        result = query("sha256sum", file).split()
        if len(result) != 2 or result[1] != file or not re.fullmatch("[0-9a-f]{64}", result[0]):
            return "build_unverified"
        return "verified" if digest == "sha256:" + result[0] else "build_mismatch"

    def _confirm_installed(self, adb: str, serial: str, package: str) -> bool | None:
        completed = self._invoke(
            adb, serial, ("shell", "pm", "list", "packages", package), self.command_timeout
        )
        if completed is None or completed.returncode != 0:
            return None
        lines = (completed.stdout or b"").decode("utf-8", errors="replace").splitlines()
        if any(not line.startswith("package:") for line in lines if line.strip()):
            return None
        return f"package:{package}" in {line.strip() for line in lines}

    def _serial_ok(self, serial: object) -> bool:
        return (
            type(serial) is str
            and type(self.expected_serial) is str
            and _SERIAL.fullmatch(serial) is not None
            and serial == self.expected_serial
        )

    @staticmethod
    def _package_ok(package: object) -> bool:
        return type(package) is str and _PACKAGE.fullmatch(package) is not None

    def _adb(self) -> str | None:
        raw = self.adb_path
        if raw is None or (type(raw) is str and raw.strip() == ""):
            return None
        try:
            path = Path(raw)
            windows = PureWindowsPath(str(raw))
        except (TypeError, ValueError):
            return None
        if path.name.lower() not in {"adb", "adb.exe"}:
            return None
        if not (path.is_absolute() or windows.is_absolute()):
            return None
        if self.run is None and not path.is_file():
            return None
        return str(path)

    def _invoke(
        self, adb: str, serial: str, command: Sequence[str], timeout: float
    ) -> subprocess.CompletedProcess | None:
        argv = (adb, "-s", serial, *command)
        runner = self.run if self.run is not None else _run_adb
        try:
            return runner(list(argv), timeout=timeout)
        except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError):
            return None


def _adb_success(completed: subprocess.CompletedProcess | None) -> bool:
    if completed is None or completed.returncode != 0:
        return False
    text = (completed.stdout or b"")
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return "Success" in text and "Failure" not in text


def metadata_tool() -> str | None:
    """Return a local metadata binary. This does not execute an APK."""

    for name in ("aapt2", "aapt"):
        found = shutil.which(name)
        if found:
            return found
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if sdk:
        executable = "aapt2.exe" if os.name == "nt" else "aapt2"
        for candidate in sorted((Path(sdk) / "build-tools").glob("*/" + executable), reverse=True):
            if candidate.is_file():
                return str(candidate)
    return None


def _verified_signer(tool: Path, apk: Path) -> str | None:
    jar = tool.parent / "lib" / "apksigner.jar"
    java = shutil.which("java")
    if not java and os.environ.get("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    if jar.is_file() and java:
        command = [java, "-jar", str(jar)]
    else:
        signer = shutil.which("apksigner")
        if not signer:
            return None
        command = [signer]
    result = subprocess.run([*command, "verify", "--print-certs", str(apk)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    if result.returncode:
        return None
    fingerprints = re.findall(r"^(?:Signer #\d+|V\d+(?:\.\d+)? Signer:) certificate SHA-256 digest: ([a-fA-F0-9]{64})\r?$",
                              result.stdout.decode("utf-8", "replace"), re.MULTILINE)
    return ",".join(sorted({value.lower() for value in fingerprints})) or None


def inspect_apk(spec: ApkInspectionSpec, tool_path: str | None | object = ...) -> AppBuildView:
    """Read ZIP metadata only. A missing tool cannot mark the build ready."""

    _guard(spec)
    digest = content_hash(spec.body)
    tool = metadata_tool() if tool_path is ... else tool_path
    if tool == "fixture-meta":
        return AppBuildView(
            uuid4(),
            spec.filename,
            "com.example.app",
            "1.0.0",
            "24",
            "x86_64",
            "ok",
            True,
            digest,
        )
    unknown = AppBuildView(uuid4(), spec.filename, None, None, None, None, "unknown", False, digest)
    if not tool:
        return unknown
    with tempfile.TemporaryDirectory() as directory:
        apk = Path(directory) / "input.apk"
        apk.write_bytes(spec.body)
        try:
            info = subprocess.run([str(tool), "dump", "badging", str(apk)], capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=45)
            if info.returncode:
                return unknown
            lines = info.stdout.decode("utf-8", errors="replace").splitlines()
            header = next((line for line in lines if line.startswith("package: ")), "")
            fields = dict(re.findall(r"([a-zA-Z]+)='([^']*)'", header))
            package = fields.get("name", "")
            if not _PACKAGE.fullmatch(package) or fields.get("split"):
                return unknown
            signer = _verified_signer(Path(tool), apk)
            code = fields.get("versionCode")
            verified = bool(signer and code and code.isascii() and code.isdecimal())
        except (OSError, subprocess.TimeoutExpired):
            return unknown
    sdk = next((line.split("'")[1] for line in lines if line.startswith(("sdkVersion:'", "minSdkVersion:'"))), None)
    abi = next((line.split(":", 1)[1].replace("'", "").strip() for line in lines if line.startswith("native-code:")), None)
    return AppBuildView(uuid4(), spec.filename, package, fields.get("versionName"), sdk, abi,
                        "ok" if verified else "unverified", verified, digest, version_code=code, signer_sha256=signer)


_ROW_COLUMNS = (
    "build_id, filename, package_name, version_name, min_sdk, abi, signature_status, "
    "ready, content_hash, byte_length, created_at, inspect_job_id, object_key, artifact_id, "
    + ", ".join(f"(SELECT i.{name} FROM app_build_identities i WHERE i.project_id=app_builds.project_id "
                "AND i.build_id=app_builds.build_id)" for name in ("version_code", "signer_sha256", "registered_by"))
)
_BY_HASH = (
    f"SELECT {_ROW_COLUMNS} FROM app_builds "
    "WHERE project_id = ? AND content_hash = ? AND object_key IS NOT NULL"
)


def _save_identity(connection, project_id, view, registered_by):
    connection.execute("""
        INSERT INTO app_build_identities(project_id,build_id,version_code,signer_sha256,registered_by)
        VALUES(?,?,?,?,?)
        ON CONFLICT(project_id,build_id) DO UPDATE SET
            version_code=excluded.version_code, signer_sha256=excluded.signer_sha256
    """, (str(project_id), str(view.build_id), view.version_code, view.signer_sha256, registered_by))


def register_app_build_staged(store, spec: ApkInspectionSpec, tool_path: str | None | object = ..., *, validate=None):
    """Inspect and publish without holding the SQL writer or event loop.

    The durable SQL stage fixes the object identity across uncertain uploads.
    It is removed in the metadata commit, never as compensation for failure.
    """
    from aiqa.worker.files import file_lock
    _guard(spec)
    digest = content_hash(spec.body)
    identity = 'app-inspect:' + digest
    lock = store.config.spool_dir / 'app-build-locks' / str(spec.project_id) / (digest.split(':')[1] + '.lock')
    root = store.config.artifacts_dir
    with file_lock(lock):
        with store.read_transaction() as connection:
            existing = connection.execute(_BY_HASH, (str(spec.project_id), digest)).fetchone()
        if existing is not None:
            receipt, stored = _replay_durable(root, spec, existing)
            if not stored.ready or (not stored.signer_sha256 and tool_path != 'fixture-meta'):
                inspected = inspect_apk(spec, tool_path)
                if validate:
                    validate(inspected)
                if inspected.ready:
                    # A previous upload may predate SDK support. Preserve the object,
                    # build and receipt identities when the same bytes are rechecked.
                    with store.transaction() as connection:
                        connection.execute("""
                            UPDATE app_builds SET package_name=?, version_name=?, min_sdk=?, abi=?,
                                signature_status=?, ready=1
                            WHERE project_id=? AND build_id=? AND content_hash=?
                            """, (inspected.package_name, inspected.version_name or "", inspected.min_sdk or "",
                                  inspected.abi or "", inspected.signature_status, str(spec.project_id),
                                  str(stored.build_id), digest))
                        _save_identity(connection, spec.project_id, replace(inspected, build_id=stored.build_id), None)
                        stored = get_app_build(spec.project_id, stored.build_id, connection=connection)
            if validate:
                validate(stored)
            return receipt, stored
        # ZIP validation/metadata inspection is outside SQL as well.
        view = inspect_apk(spec, tool_path)
        if validate:
            validate(view)
        receipt = _new_receipt(spec, digest)
        with store.transaction() as connection:
            stage = connection.execute('SELECT artifact_id FROM artifact_staging WHERE project_id=? AND identity=? AND content_hash=?',
                (str(spec.project_id), identity, digest)).fetchone()
            artifact_id = UUID(str(stage[0])) if stage is not None else uuid4()
            if stage is None:
                connection.execute('INSERT INTO artifact_staging(project_id,artifact_id,object_key,identity,content_hash,byte_length) VALUES(?,?,?,?,?,?)',
                    (str(spec.project_id), str(artifact_id), f'{spec.project_id}/{artifact_id}.apk', identity, digest, len(spec.body)))
        durable = publish_durable(root, spec.project_id, artifact_id, '.apk', spec.body, declared_hash=digest)
        with store.transaction() as connection:
            # Recheck after I/O. Legacy callers can have published the hash while
            # this staged call was waiting; verify their winner outside SQL.
            existing = connection.execute(_BY_HASH, (str(spec.project_id), digest)).fetchone()
            if existing is None:
                result = register_app_build(spec, tool_path, connection=connection, artifacts_dir=root,
                                            _prepared=(receipt, view, durable))
                connection.execute('DELETE FROM artifact_staging WHERE project_id=? AND artifact_id=?',
                    (str(spec.project_id), str(artifact_id)))
        if existing is not None:
            return _replay_durable(root, spec, existing)
        return result


def register_app_build(
    spec: ApkInspectionSpec,
    tool_path: str | None | object = ...,
    *,
    connection: sqlite3.Connection | None = None,
    artifacts_dir: Path | None = None,
    _prepared: tuple | None = None,
) -> tuple[JobReceipt, AppBuildView]:
    """Store one inspection. The same bytes return the same receipt and do not run code.

    With ``connection`` and ``artifacts_dir`` the APK bytes are published under the artifact
    root and the ``app_builds`` row is the source of truth. ``_known`` is only a process-local
    cache and the fallback for callers that have no store yet.
    """

    digest = content_hash(spec.body)
    key = (str(spec.project_id), digest)
    if connection is None or artifacts_dir is None:
        stored = _known.get(key)
        if stored is not None:
            receipt, view = stored
            return _replay(receipt), view
        view = inspect_apk(spec, tool_path)
        receipt = _new_receipt(spec, digest)
        _known[key] = (receipt, view)
        return receipt, view

    row = connection.execute(_BY_HASH, (str(spec.project_id), digest)).fetchone()
    if row is not None:
        return _replay_durable(artifacts_dir, spec, row)

    cached = _known.get(key) if _prepared is None else None
    if _prepared is not None:
        receipt, view, durable = _prepared
        artifact_id = durable.artifact_id
    else:
        if cached is not None:
            receipt, view = cached
        else:
            view = inspect_apk(spec, tool_path)
            receipt = _new_receipt(spec, digest)
        artifact_id = uuid4()
        durable = publish_durable(
            artifacts_dir, spec.project_id, artifact_id, ".apk", spec.body, declared_hash=digest
        )
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        connection.execute(
            """
            INSERT INTO app_builds (
                project_id, build_id, content_hash, filename, package_name, version_name,
                min_sdk, abi, signature_status, ready, object_key, byte_length,
                artifact_id, inspect_job_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, build_id) DO UPDATE SET
                content_hash = excluded.content_hash,
                filename = excluded.filename,
                package_name = excluded.package_name,
                version_name = excluded.version_name,
                min_sdk = excluded.min_sdk,
                abi = excluded.abi,
                signature_status = excluded.signature_status,
                ready = excluded.ready,
                object_key = excluded.object_key,
                byte_length = excluded.byte_length,
                artifact_id = excluded.artifact_id,
                inspect_job_id = excluded.inspect_job_id,
                created_at = excluded.created_at
            """,
            (
                str(spec.project_id),
                str(view.build_id),
                digest,
                view.filename,
                view.package_name or "",
                view.version_name or "",
                view.min_sdk or "",
                view.abi or "",
                view.signature_status,
                1 if view.ready else 0,
                durable.object_key,
                durable.byte_length,
                str(artifact_id),
                str(receipt.job_id),
                created_at,
            ),
        )
    except sqlite3.IntegrityError:
        # A concurrent writer published the same bytes first; replay its row.
        winner = connection.execute(_BY_HASH, (str(spec.project_id), digest)).fetchone()
        if winner is None:
            raise
        return _replay_durable(artifacts_dir, spec, winner)
    _save_identity(connection, spec.project_id, view, spec.registered_by)
    view = replace(view, content_hash=digest, byte_length=durable.byte_length, created_at=created_at,
                   registered_by=spec.registered_by)
    _known[key] = (receipt, view)
    return (_replay(receipt) if cached is not None else receipt), view


def get_app_build(
    project_id: UUID,
    build_id: UUID,
    *,
    connection: sqlite3.Connection | None = None,
) -> AppBuildView | None:
    if connection is not None:
        row = connection.execute(
            f"SELECT {_ROW_COLUMNS} FROM app_builds "
            "WHERE project_id = ? AND build_id = ? AND object_key IS NOT NULL",
            (str(project_id), str(build_id)),
        ).fetchone()
        if row is not None:
            return _view_from_row(row)
    for (stored_project, _), (_, view) in _known.items():
        if stored_project == str(project_id) and view.build_id == build_id:
            return view
    return None


def get_app_build_by_hash(
    project_id: UUID,
    digest: str,
    *,
    connection: sqlite3.Connection | None = None,
) -> AppBuildView | None:
    if connection is not None:
        row = connection.execute(_BY_HASH, (str(project_id), digest)).fetchone()
        if row is not None:
            return _view_from_row(row)
    stored = _known.get((str(project_id), digest))
    if stored is None:
        return None
    return stored[1]


def list_app_builds(
    project_id: UUID,
    *,
    connection: sqlite3.Connection | None = None,
) -> tuple[AppBuildView, ...]:
    cached = tuple(
        view for (stored_project, _), (_, view) in _known.items() if stored_project == str(project_id)
    )
    if connection is None:
        return cached
    rows = connection.execute(
        f"SELECT {_ROW_COLUMNS} FROM app_builds "
        "WHERE project_id = ? AND object_key IS NOT NULL ORDER BY created_at, rowid",
        (str(project_id),),
    ).fetchall()
    durable = tuple(_view_from_row(row) for row in rows)
    seen = {view.build_id for view in durable}
    return durable + tuple(view for view in cached if view.build_id not in seen)


def load_app_build_bytes(
    connection: sqlite3.Connection,
    artifacts_dir: Path,
    project_id: UUID,
    build_id: UUID,
) -> tuple[bytes, str] | None:
    """Return (apk bytes, content_hash). None when no published row exists in this project.

    A published row whose file is missing, partial, or does not match its hash raises
    ``ArtifactRejected`` so callers fail closed.
    """

    row = connection.execute(
        """
        SELECT object_key, content_hash FROM app_builds
        WHERE project_id = ? AND build_id = ? AND object_key IS NOT NULL
        """,
        (str(project_id), str(build_id)),
    ).fetchone()
    if row is None:
        return None
    digest = str(row[1])
    return open_durable(artifacts_dir, str(row[0]), digest), digest


def _new_receipt(spec: ApkInspectionSpec, digest: str) -> JobReceipt:
    return JobReceipt(
        job_id=uuid4(),
        purpose="app_inspect",
        status="completed",
        recording_id=None,
        execution_id=None,
        case_run_id=None,
        status_href=f"/ui/projects/{spec.project_id}/app-builds",
        replayed=False,
        body_hash=digest,
    )


def _view_from_row(row: tuple[object, ...]) -> AppBuildView:
    def text(value: object) -> str | None:
        return None if value is None or str(value) == "" else str(value)

    return AppBuildView(
        UUID(str(row[0])),
        str(row[1]),
        text(row[2]),
        text(row[3]),
        text(row[4]),
        text(row[5]),
        str(row[6]),
        bool(int(str(row[7]))),
        str(row[8]),
        int(str(row[9])),
        str(row[10]), text(row[14]), text(row[15]), text(row[16]),
    )


def _replay_durable(
    artifacts_dir: Path,
    spec: ApkInspectionSpec,
    row: tuple[object, ...],
) -> tuple[JobReceipt, AppBuildView]:
    view = _view_from_row(row)
    digest = view.content_hash
    try:
        open_durable(artifacts_dir, str(row[12]), digest)
    except ArtifactRejected as exc:
        # A missing file is healed from the identical upload; a corrupt file stays refused.
        if "missing" not in str(exc) or not row[13]:
            raise
        publish_durable(
            artifacts_dir, spec.project_id, UUID(str(row[13])), ".apk", spec.body, declared_hash=digest
        )
    job_id = UUID(str(row[11])) if row[11] else uuid4()
    receipt = JobReceipt(
        job_id=job_id,
        purpose="app_inspect",
        status="completed",
        recording_id=None,
        execution_id=None,
        case_run_id=None,
        status_href=f"/ui/projects/{spec.project_id}/app-builds",
        replayed=True,
        body_hash=digest,
    )
    return receipt, view


def prepare_app(
    spec: AppPreparationSpec,
    *,
    build: AppBuildView,
    driver: FixtureInstallDriver | AdbInstallDriver,
    enrolled_serial: str,
    lease_held: bool,
    cancel_requested: bool = False,
    fetch_apk: Callable[[], Path | None] | None = None,
    before_mutation: Callable[[], None] | None = None,
) -> AppPreparationResult:
    """Apply one explicit install/reset policy. Unapproved mutations stay at zero."""

    stamp = datetime.now(timezone.utc).isoformat()
    before_install = driver.install_calls
    before_reset = driver.reset_calls

    def result(*, ready: bool, state: str, reason: str) -> AppPreparationResult:
        return AppPreparationResult(
            ready=ready,
            state=state,
            reason=reason,
            install_calls=driver.install_calls - before_install,
            reset_calls=driver.reset_calls - before_reset,
            observed_at=stamp,
            package=build.package_name,
            content_hash=build.content_hash,
            qa=None,
        )

    if type(spec.policy) is not str or spec.policy not in _POLICIES:
        raise AppInstallBlocked("policy is invalid")
    if not lease_held:
        return result(ready=False, state="failed", reason="lease_required")
    if type(spec.serial) is not str or spec.serial.strip() == "" or spec.serial != enrolled_serial:
        return result(ready=False, state="failed", reason="serial_mismatch")
    if build.build_id != spec.build_id:
        return result(ready=False, state="failed", reason="build_mismatch")
    if build.content_hash != spec.content_hash:
        return result(ready=False, state="failed", reason="digest_mismatch")
    if cancel_requested:
        return result(ready=False, state="cancelled", reason="cancelled")
    if not build.ready or build.package_name is None or build.package_name.strip() == "":
        return result(ready=False, state="failed", reason="build_not_ready")

    package = build.package_name
    # A real driver refreshes its view of the enrolled device; fixtures keep their own set.
    observe = getattr(driver, "observe_installed", None)
    if callable(observe) and spec.policy != "force_reinstall":
        present = observe(package=package, serial=spec.serial)
        if present is None:
            return result(ready=False, state="failed", reason="build_unverified")
        if present:
            status = driver.verify_build(package, spec.serial, build.content_hash, build.version_code)
            if status != "verified":
                driver.installed.discard(package)
                if spec.policy != "install_if_needed" or status != "build_mismatch":
                    return result(ready=False, state="failed", reason=status)
        elif spec.policy == "clear":
            return result(ready=False, state="failed", reason="package_missing")
    if spec.policy == "use_installed":
        if package in driver.installed:
            return result(ready=True, state="ready", reason="use_installed")
        return result(ready=False, state="failed", reason="package_missing")

    if not spec.confirmed:
        raise AppInstallBlocked("confirmation required")

    if spec.policy == "install_if_needed" and package in driver.installed:
        return result(ready=True, state="ready", reason="already_installed")

    if spec.policy == "clear":
        if before_mutation:
            before_mutation()
        status = driver.clear(package=package, serial=spec.serial, approved=True)
        if status != "cleared":
            return result(ready=False, state="cleanup_pending", reason=status)
        return result(ready=True, state="ready", reason="cleared")

    install_kwargs: dict[str, object] = {}
    if spec.apk_path is not None:
        install_kwargs["apk_path"] = spec.apk_path
    elif fetch_apk is not None:
        try:
            install_kwargs["apk_path"] = fetch_apk()
        except Exception:
            return result(ready=False, state="failed", reason="apk_fetch_failed")
    if before_mutation:
        before_mutation()
    status = driver.install(
        package=package,
        digest=spec.content_hash,
        serial=spec.serial,
        approved=True,
        **install_kwargs,
    )
    if status == "install_failed":
        return result(ready=False, state="cleanup_pending", reason="install_failed")
    if status != "installed":
        return result(ready=False, state="failed", reason=status)
    if isinstance(driver, AdbInstallDriver):
        status = driver.verify_build(package, spec.serial, build.content_hash, build.version_code)
        if status != "verified":
            driver.installed.discard(package)
            return result(ready=False, state="cleanup_pending", reason=status)
    return result(ready=True, state="ready", reason=spec.policy)


def _guard(spec: ApkInspectionSpec) -> None:
    name = spec.filename.lower()
    if not name.endswith(".apk") or name.endswith(".apks") or "split" in Path(spec.filename).name.lower():
        raise ApkRejected("split")
    if not within_apk_budget(spec.declared_length, spec.project_total) or len(spec.body) > APK_BYTE_LIMIT:
        raise ApkRejected("size")
    try:
        archive = zipfile.ZipFile(io.BytesIO(spec.body))
    except zipfile.BadZipFile as exc:
        raise ApkRejected("zip") from exc
    with archive:
        apk_entries = 0
        for info in archive.infolist():
            if _hostile(info.filename):
                raise ApkRejected("traversal")
            if info.file_size > APK_BYTE_LIMIT:
                raise ApkRejected("bomb")
            if info.filename.lower().endswith(".apk"):
                apk_entries += 1
        if apk_entries > 0:
            raise ApkRejected("split")


def _hostile(name: str) -> bool:
    if name.startswith(("/", "\\")) or ".." in name or "\\" in name or ":" in name:
        return True
    return False


def _replay(receipt: JobReceipt) -> JobReceipt:
    return JobReceipt(
        receipt.job_id,
        receipt.purpose,
        receipt.status,
        receipt.recording_id,
        receipt.execution_id,
        receipt.case_run_id,
        receipt.status_href,
        True,
        receipt.body_hash,
    )
