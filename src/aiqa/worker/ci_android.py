"""Prepare one CI case on the same ADB device and lease used for replay."""
from datetime import datetime, timezone
from uuid import UUID

from aiqa.environments.app_builds import AdbInstallDriver, AppPreparationSpec, prepare_app
from aiqa.worker.android_prepare import AppPreparationFailed


def prepare_ci_case(claim, package, driver, fetch_build, fetch_apk, checkpoint):
    snapshot = claim["snapshot"]
    limits = snapshot["limits"]
    advisory = "feature" in limits
    ci = limits["feature" if advisory else "ci"]
    valid = (snapshot["purpose"] in ("recording","trial") and ci.get("candidate_id") and not limits.get("approval_id")
             and limits.get("self_healing_enabled",False) is False and "ci" not in limits) if advisory else (
             snapshot["purpose"]=="regression" and limits.get("approval_id") and limits.get("self_healing_enabled") is False)
    serial = snapshot.get("serial")
    if (not valid or not isinstance(driver, AdbInstallDriver)
            or not ci.get("run_id") or ci.get("reset") != "clear_package"
            or not serial or serial != ci["serial"] or serial != driver.expected_serial
            or claim["physical_key_id"] != limits["resource_id"] or claim["worker_id"] != ci["worker_id"]
            or limits.get("build_package") != package):
        raise AppPreparationFailed("precondition_failed")
    project = UUID(claim["project_id"])
    resource, build_id = UUID(limits["resource_id"]), UUID(limits["build_id"])
    digest = limits["build_hash"]
    deadline = datetime.fromisoformat(ci["deadline"])

    def gate():
        checkpoint()
        if datetime.now(timezone.utc) >= deadline:
            raise AppPreparationFailed("time_budget")

    gate()
    build = fetch_build(project, build_id, digest)
    if (not build or build.package_name != package or build.version_code != limits["build_version_code"]
            or not build.signer_sha256 or build.signer_sha256 != limits["build_signer_sha256"]):
        raise AppPreparationFailed("build_mismatch")

    def download():
        gate()
        path = fetch_apk(project, build_id, digest)
        gate()
        return path

    def apply(policy):
        gate()
        result = prepare_app(AppPreparationSpec(project, resource, build_id, digest, serial, policy, True),
            build=build, driver=driver, enrolled_serial=serial, lease_held=True, fetch_apk=download,
            before_mutation=gate)
        if not result.ready:
            raise AppPreparationFailed(result.reason)
        return result

    installed = apply("install_if_needed")
    cleared = apply("clear")
    if cleared.reset_calls != 1:
        raise AppPreparationFailed("precondition_failed")
    gate()
    return {"ci_run_id": ci["run_id"], "reset": "cleared", "install": installed.reason,
            "resource_id": str(resource), "generation": claim["generation"]}
