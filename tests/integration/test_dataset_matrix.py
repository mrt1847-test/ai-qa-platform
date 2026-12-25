import asyncio
import json
import sqlite3

import httpx

from test_dataset_preflight import fixture_rows
from test_rx86_healing_execution import _common, healing_execution, healing_metadata
from ux_support import ux_app, session


def test_matrix_filters_environment_and_pins_each_admitted_item(healing_execution):
    f = healing_execution
    project = f["project"]
    env = f["item"]["environment_revision_id"]
    base = f"/api/v1/projects/{project}"

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f["app"]), base_url="http://127.0.0.1") as client:
            headers = await session(client, project)
            first = {"environment_revision_id": env, "member_type": "member", "payment_method": "card", "product_id": "PRIVATE-PRODUCT"}
            data = fixture_rows(first, {**first, "member_type": "guest"}, {**first, "environment_revision_id": "STG"})
            saved = await client.post(base + "/datasets", json=data, headers={**headers, "Idempotency-Key": "orders"})
            assert saved.status_code == 201, saved.text
            version = saved.json()["id"]
            item = {**f["item"], "dataset_version_id": version}
            matrix = await client.get(base + f"/datasets/{version}/choices", headers=headers, params={
                "environment_revision_id": env, "case_version_id": item["case_version_id"]})
            assert matrix.status_code == 200, matrix.text
            assert [v["id"] for v in matrix.json()["rows"]] == ["r1", "r2"]
            assert "PRIVATE-PRODUCT" not in matrix.text
            common = _common(source="selection", self_healing_enabled=False)
            async def preview(rows):
                return (await client.post(base + "/execution-previews", headers=headers, json={
                    **common, "selection": {"items": [{**item, "data_rows": rows}]}})).json()
            assert not (await preview(["r1", "r3"]))["ready"]
            ready = await preview(["r1", "r2"])
            assert ready["ready"], ready
            assert [v["row_id"] for v in ready["resolved_items"]] == ["r1", "r2"]
            assert (await preview(["r2", "r1"]))["preview_hash"] != ready["preview_hash"]
            payload = {**common, "items": ready["resolved_items"], "preview_hash": ready["preview_hash"]}
            response = await client.post(base + "/executions", json=payload, headers={**headers, "Idempotency-Key": "row-run"})
            assert response.status_code in (200, 201), response.text

    asyncio.run(run())
    with sqlite3.connect(f["database"]) as conn:
        jobs = conn.execute("SELECT case_run_id, limits FROM jobs WHERE purpose='regression'").fetchall()
        assert len(jobs) == len({job[0] for job in jobs}) == 2
        assert {json.loads(job[1])["dataset_pin"]["row_id"] for job in jobs} == {"r1", "r2"}
        assert "PRIVATE-PRODUCT" not in str(jobs)


def test_only_values_can_change_within_saved_schema_and_account(healing_execution):
    from aiqa.domain.datasets import execution_data_pin
    from aiqa.domain.hashing import canonical_hash, SCHEMA_VERSION
    from uuid import uuid4
    import pytest

    f = healing_execution
    project, case, env = f["project"], f["case"], f["item"]["environment_revision_id"]
    with sqlite3.connect(f["database"]) as db:
        dataset = str(uuid4())
        db.execute("INSERT INTO datasets(project_id,dataset_id,name,next_revision) VALUES (?,?,?,10)",
                   (project, dataset, "Orders"))
        settings = {"target_kind": "web"}

        def save(number, values, **extra):
            version = str(uuid4())
            row = fixture_rows(values)
            body = {"schema": row["row_schema"], "rows": row["rows"], "case_id": case, "secret_ref": None, **extra}
            db.execute("INSERT INTO dataset_versions(project_id,dataset_id,version_id,revision,body_json,content_hash,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
                       (project, dataset, version, number, json.dumps(body), canonical_hash(body, SCHEMA_VERSION), "fixture", "2026-01-01"))
            return version

        def pin(version):
            return execution_data_pin(db, project, case, settings, env, version, "r1")

        settings["data_revision_id"] = save(1, {"product_id": "A"})
        assert pin(save(2, {"product_id": "B"}))["dataset_pin"]["case_id"] == case
        for version in (save(3, {"item": "A"}), save(4, {"product_id": "A"}, case_id=str(uuid4())),
                        save(5, {"product_id": "A"}, secret_ref={"ref_id": str(uuid4()), "revision": 1}), None):
            with pytest.raises(ValueError):
                pin(version)


def test_selected_row_goes_only_to_the_bound_claim(ux_app):
    from datetime import datetime, timezone
    from uuid import UUID, uuid4
    from aiqa.api.auth import bound_auth_store, enroll_worker
    from aiqa.store.models import Actor
    from aiqa.worker.case_context import resolve_claim_case_context
    from test_w20 import _seed

    app, project, db = ux_app
    base = f"/api/v1/projects/{project}"
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            headers = await session(client, project)
            async def save(path, body, key):
                response = await client.post(base + path, json=body, headers={**headers, "Idempotency-Key": key})
                assert response.status_code in (200,201), response.text
                return response.json()

            case = (await save("/cases", {"name":"row input"}, "case"))["case_id"]
            data = fixture_rows({"product_id": "PRIVATE-ONE"}, {"product_id":"P2"}, case_id=case)
            data_id = (await save("/datasets", data, "data"))["id"]
            version = await save(f"/cases/{case}/versions", {
                "definition": {"variables":{"row_input_2_product_id":"ada"},
                               "final_expected":[{"id":"check-1","kind":"text","expected":"Done"}]},
                "settings":{"target_kind":"web", "data_revision_id":data_id}}, "inputs")
            env, resource = str(uuid4()), str(uuid4())
            approved = _seed(db, project, case, version["id"], env, resource)
            common = _common(self_healing_enabled=False)
            item = dict(entry_id="first", case_version_id=approved["version_id"], approval_id=approved["approval_id"],
                        environment_revision_id=env, resource_id=resource, dataset_version_id=data_id, row_id="r2")
            preview = await save("/execution-previews", {**common, "selection":{"items":[item]}}, "preview")
            assert preview["ready"], preview["blockers"]
            await save("/executions", {**common,"preview_hash":preview["preview_hash"],"items":preview["resolved_items"]}, "admit")
            store = app.state.open_store()
            try:
                with bound_auth_store(store):
                    token = enroll_worker(Actor(uuid4(), UUID(project), True), "worker-w2002", "regression")
            finally:
                store.close()
            response = await client.post("/api/v1/worker/claims", json={"project_id":project, "boot_id":"fixture-boot",
                "now":datetime.now(timezone.utc).isoformat()}, headers={"Authorization":"Bearer "+token,"Idempotency-Key":"data-claim"})
            assert response.status_code == 200, response.text
            assert "PRIVATE-ONE" not in response.text
            job = response.json()
            context = resolve_claim_case_context(job, required=True)
            assert context.to_document()["row_inputs"] == [
                {"column":"product_id","step":2,"recorded":"ada","value":"P2"}]
            assert "P2" not in json.dumps(job["snapshot"]["limits"])
    asyncio.run(run())
