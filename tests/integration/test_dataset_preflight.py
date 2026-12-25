import asyncio
import sqlite3
from uuid import uuid4

import httpx
import pytest

from acceptance.test_w17 import _case, _packages, _selection
from test_rx95_worker_healing_pin import healing_claim, admitted_healing, healing_execution, healing_metadata
from ux_support import session, ux_app


def fixture_rows(*values, **extra):
    return {
        "name": "QA",
        "row_schema": {"columns": [{"name": key, "type": "string"} for key in values[0]]},
        "rows": [{"id": f"r{i}", "values": row} for i, row in enumerate(values, 1)],
        **extra,
    }


def test_preflight_blocks_wrong_environment_missing_fixture_and_expired_account(ux_app):
    app, project, db = ux_app
    bare, case = asyncio.run(_case(app, project))
    env, resource = str(uuid4()), str(uuid4())
    version, _, _ = _packages(db, project, case, bare, env, resource)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            headers = await session(client, project)
            payload = _selection(version, env, resource, False)
            for i, values in enumerate((
                {"environment": "STG"}, {"product_id": " "},
                {"account_expires_at": "2000-01-01T00:00:00Z"},
                {"account_expires_at": "2099-01-01T00:00:00Z"},
                {"environment_revision_id": str(uuid4())},
                {"environment_revision_id": env, "product_id": "P-1"},
            )):
                response = await client.post(f"/api/v1/projects/{project}/datasets",
                    json=fixture_rows(values), headers={**headers, "Idempotency-Key": f"data-{i}"})
                assert response.status_code == 201
                payload["selection"]["items"][0]["dataset_version_id"] = response.json()["id"]
                result = await client.post(f"/api/v1/projects/{project}/execution-previews", json=payload, headers=headers)
                assert result.status_code == 200, result.text
                assert result.json()["ready"] == (i == 5), result.text
                if i != 5:
                    assert "PRECONDITION_FAILED" in {b["code"] for b in result.json()["blockers"]}
    asyncio.run(run())
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0


def test_target_and_account_are_checked_before_dispatch():
    from aiqa.domain.datasets import validate_target, validate_fixture
    env = {"target_kind": "android", "package": "org.shop.dev"}
    with pytest.raises(ValueError):
        validate_target(env, {"target_kind": "android", "android_package": "org.shop.stg"})
    web = {"target_kind": "web", "allowlist": ["https://dev.example.org"]}
    for url in ("https://dev.example.org.evil.org", "https://user@dev.example.org", "http://dev.example.org"):
        with pytest.raises(ValueError):
            validate_target(web, {"target_kind": "web", "web_url": url})
    validate_target(web, {"target_kind": "web", "web_url": "https://dev.example.org/products"})
    with pytest.raises(ValueError):
        validate_fixture({"account_expires_at": "2000-01-01T00:00:00Z"}, "DEV", "rev", True)
    validate_fixture({"account_expires_at": "2099-01-01T00:00:00Z"}, "DEV", "rev", True)


def test_claim_requires_exact_row_and_secret_revision(healing_claim):
    import copy
    from aiqa.worker.case_context import resolve_claim_case_context, CaseContextRejected

    resolve_claim_case_context(healing_claim, required=True)
    for change in ("row_id", "account_expires_at", "secret_ref", "case_id", "environment_revision_id"):
        claim = copy.deepcopy(healing_claim)
        limits = claim["snapshot"]["limits"]
        assert "values" not in limits["dataset_pin"]
        limits["dataset_pin"][change] = str(uuid4())
        with pytest.raises(CaseContextRejected):
            resolve_claim_case_context(claim, required=True)
    del limits["dataset_pin"]
    with pytest.raises(CaseContextRejected):
        resolve_claim_case_context(claim, required=True)
