"""Public CI responses. Evidence URLs still require an authenticated project session."""
from typing import Literal

from pydantic import BaseModel


class CiError(BaseModel):
    error: str


class RunAccepted(BaseModel):
    run_id: str


class FeatureAccepted(BaseModel):
    feature_id: str
    advisory: Literal[True]


class Screenshot(BaseModel):
    artifact_id: str
    sha256: str
    url: str


Verdict = Literal["PASS", "FAIL", "INCONCLUSIVE"]


class CiAssertion(BaseModel):
    check_id: str
    method: str
    evaluated: bool
    verdict: Verdict
    reason: str | None
    screenshots: list[Screenshot]
    model_call_id: str | None


class SmokeCase(BaseModel):
    case_run_id: str
    case_id: str
    case_version_id: str
    status: str
    result: str | None
    result_url: str
    installation_verified: bool
    approval_valid: bool | None = None
    assertions: list[CiAssertion]
    passed: bool
    reason: str | None = None


class CiIdentity(BaseModel):
    run_id: str
    ci_run_id: str
    github_run_id: str | None
    commit_sha: str
    apk_sha256: str
    result_url: str
    deadline: str


class SmokeReport(CiIdentity):
    status: Literal["queued", "running", "passed", "failed", "timed_out"]
    deployable: bool
    cases: list[SmokeCase]


class Requirement(BaseModel):
    line: int
    text: str
    planned: bool
    evaluated: bool


class Coverage(BaseModel):
    total: int
    planned: int
    evaluated: int


class AdvisoryCase(BaseModel):
    line: int
    objective: str
    resource_id: str
    expected: str
    case_id: str
    case_version_id: str | None
    recording_id: str | None
    status: str
    reason: str | None
    verdict: Verdict
    approved: bool
    review_url: str
    result_url: str | None = None
    assertions: list[CiAssertion]


class AdvisoryReport(CiIdentity):
    feature_id: str
    pr_number: int
    title: str
    advisory: Literal[True]
    status: Literal["planning", "running", "finished", "timed_out", "error"]
    reason: str | None
    verdict: Verdict
    coverage: Coverage
    requirements: list[Requirement]
    cases: list[AdvisoryCase]
