"""Server-owned CI scopes. Neither credentials nor policy are supplied in APK metadata."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from aiqa.domain.hashing import canonical_hash
from aiqa.store.models import Actor


class CiRejected(Exception):
    def __init__(self, code, status=422):
        self.code, self.status = code, status


@dataclass(frozen=True)
class Scope:
    project: UUID
    suite: UUID
    resource: UUID
    timeout: int
    signer: str
    feature: tuple[str, str, str] | None

    @property
    def key(self):
        # Preserve existing execution IDs and replay semantics across token rotation.
        return canonical_hash([str(self.project), str(self.suite), str(self.resource), self.signer], "canon-json-v1")

    @property
    def actor(self):
        return Actor(uuid5(NAMESPACE_URL, "aiqa:ci:" + self.key), self.project, False)


_FEATURE = {"feature_actor_id", "feature_environment_revision_id", "feature_stage"}
_FIELDS = {"token_sha256", "project_id", "suite_version_id", "resource_id", "signer_sha256", "timeout_seconds"} | _FEATURE


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _parse(row, legacy):
    if not isinstance(row, dict) or row.keys() - _FIELDS:
        raise ValueError
    if any(not isinstance(v, str) for k, v in row.items() if k != "timeout_seconds"):
        raise ValueError
    timeout = row.get("timeout_seconds", 3600)
    if legacy:
        timeout = int(timeout)
    signer = row.get("signer_sha256", "").lower()
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError
    if (signer or not legacy) and not re.fullmatch("[0-9a-f]{64}", signer):
        raise ValueError
    feature = None
    if row.keys() & _FEATURE:
        try:
            stage = row["feature_stage"]
            if stage not in ("DEV", "STG"):
                raise ValueError
            feature = (str(UUID(row["feature_actor_id"])), str(UUID(row["feature_environment_revision_id"])), stage)
        except (ValueError, KeyError):
            if not legacy:
                raise
    return Scope(UUID(row["project_id"]), UUID(row["suite_version_id"]), UUID(row["resource_id"]),
                 timeout, signer, feature)


def _registry():
    raw = os.environ.get("AIQA_CI_SCOPES_JSON")
    if raw is None:
        rows = [{k: os.environ["AIQA_CI_"+k.upper()] for k in _FIELDS if "AIQA_CI_"+k.upper() in os.environ}]
        if not re.fullmatch("[0-9a-f]{64}", rows[0].get("token_sha256", "")):
            return {}
    else:
        try:
            rows = json.loads(raw, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise CiRejected("ci_not_configured", 503) from None
    try:
        if not isinstance(rows, list) or not rows:
            raise ValueError
        scopes, keys = {}, set()
        for row in rows:
            scope = _parse(row, raw is None)
            digest = row["token_sha256"]
            if not re.fullmatch("[0-9a-f]{64}", digest) or digest in scopes or scope.key in keys:
                raise ValueError
            scopes[digest] = scope
            keys.add(scope.key)
        return scopes
    except (KeyError, ValueError, TypeError):
        raise CiRejected("ci_not_configured", 503) from None


def authenticate(token):
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    matched = None
    for configured, scope in _registry().items():
        if hmac.compare_digest(configured, digest):
            matched = scope
    if matched is None:
        raise CiRejected("unauthorized", 401)
    return matched


def current_feature(scope_key):
    return next((scope.feature for scope in _registry().values() if scope.key == scope_key), None)


def run_identity(stored):
    # Pre-existing numeric values in github_run_id are GitHub IDs.
    if stored.startswith("ci:"):
        return dict(ci_run_id=stored[3:], github_run_id=None)
    return dict(ci_run_id=stored, github_run_id=stored)
