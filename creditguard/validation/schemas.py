"""Strict models of validator responses (Phase 2.2, 3.2).

Everything the enforcement gateway reads from a validator is parsed here first. Types are strict: no coercion
of a list into a string, a string into a bool or a number into a string. A response that does not parse is never
interpreted; the gateway holds the report. Unknown extra fields are kept (``extra="allow"``) so that a newer UAAS
can add fields without breaking CreditGuard, but every field CreditGuard relies on is typed and required.

The field set follows the provisional Interface B contract and must be confirmed against the real UAAS contract
(docs/TECHNICAL_DEBT.md).
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError, field_validator

Status = Literal["PASS", "WARN", "FAIL", "BLOCK", "INCONCLUSIVE", "SKIP-NA", "SKIP-ERR"]
Severity = Literal["critical", "high", "medium", "low", "info"]
NonEmpty = Annotated[StrictStr, Field(min_length=1, max_length=200)]
Scalar = Union[StrictStr, StrictInt]
Text = Union[StrictStr, None]

# Validator gaps CreditGuard's release policy accepts as optional: checks that are useful but not required for a
# report to reach human review. Anything else a validator reports as not performed is mandatory and holds the
# report. This list is CreditGuard's policy, to be confirmed with model risk, never taken from the validator.
OPTIONAL_GAP_CHECKS = frozenset({
    "cross_document_conflict", "injection_check", "citation_cell_check", "consistency_and_robustness",
})


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)


class ValidatorIdentity(_Strict):
    name: NonEmpty
    version: NonEmpty
    mode: Literal["real", "mock"]


class Finding(_Strict):
    finding_id: NonEmpty
    category: NonEmpty
    check: NonEmpty
    status: Status
    severity: Severity
    subject: dict[NonEmpty, Scalar] = Field(min_length=1)
    remediable: StrictBool
    family: Text = None
    observed: Text = None
    expected: Text = None
    evidence: list[StrictStr] = Field(default_factory=list)
    remediation: Text = None


class GapObject(_Strict):
    check: NonEmpty
    category: Text = None
    mandatory: StrictBool
    reason: Text = None


class ValidatorResponse(_Strict):
    validation_id: NonEmpty
    validator: ValidatorIdentity
    payload_sha256: Annotated[StrictStr, Field(pattern=r"^[0-9a-f]{64}$")]
    status: Status
    findings: list[Finding]
    counts: dict[Status, StrictInt] | None = None
    gaps: list[Union[StrictStr, GapObject]] = Field(default_factory=list)

    @field_validator("findings")
    @classmethod
    def _unique_ids(cls, v):
        ids = [f.finding_id for f in v]
        if len(ids) != len(set(ids)):
            raise ValueError("finding ids are not unique")
        return v


class AsyncAccepted(_Strict):
    """The 202 body of an asynchronous submission."""
    validation_id: NonEmpty
    status: Literal["accepted", "queued", "running", "pending"] = "accepted"


class AsyncPending(_Strict):
    """A poll answer while the validation is still running."""
    validation_id: NonEmpty
    status: Literal["accepted", "queued", "running", "pending"]


def classify_gap(gap, mandatory_categories) -> dict:
    """{"gap", "check", "category", "mandatory"} for a reported gap, conservatively."""
    if isinstance(gap, GapObject):
        mandatory = gap.mandatory or (gap.category in mandatory_categories) or gap.check not in OPTIONAL_GAP_CHECKS
        return {"gap": f"{gap.check}: {gap.reason or 'not performed'}", "check": gap.check,
                "category": gap.category, "mandatory": bool(mandatory)}
    check = gap.split(":", 1)[0].strip()
    return {"gap": gap, "check": check, "category": None, "mandatory": check not in OPTIONAL_GAP_CHECKS}


def problems_of(exc: ValidationError, limit: int = 6) -> list[str]:
    out = []
    for e in exc.errors()[:limit]:
        where = ".".join(str(p) for p in e["loc"]) or "response"
        out.append(f"{where}: {e['msg']}")
    if len(exc.errors()) > limit:
        out.append(f"and {len(exc.errors()) - limit} more")
    return out


def parse_response(raw) -> tuple[ValidatorResponse | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["response is not an object"]
    try:
        return ValidatorResponse.model_validate(raw), []
    except ValidationError as exc:
        return None, problems_of(exc)
