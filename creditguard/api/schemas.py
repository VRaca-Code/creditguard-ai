"""Typed request and response models (Pydantic v2) for the FastAPI routes and the OpenAPI document."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReportState = Literal["DRAFT", "AWAITING_VALIDATION", "VALIDATING", "VALIDATION_FAILED", "VALIDATION_INCONCLUSIVE",
                      "VALIDATION_UNAVAILABLE", "VALIDATED", "AWAITING_HUMAN_REVIEW", "REVIEWED", "RELEASED",
                      "SUPERSEDED", "ARCHIVED", "STANDALONE_REVIEW", "STANDALONE_APPROVED"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DocumentIn(Strict):
    # Preserve source document text for evidence and policy hash integrity.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    id: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._:-]+$")
    text: str = Field(min_length=1, max_length=2_000_000)

    @field_validator("id", mode="before")
    @classmethod
    def normalize_id(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("text")
    @classmethod
    def preserve_document_text(cls, v):
        if not v.strip():
            raise ValueError("document text must not be blank")
        return v


class DemoFault(Strict):
    node: str
    type: str | None = None
    field: str | None = None
    value: str | float | int | None = None
    persistent: bool = False


class AssessmentIn(Strict):
    task: str = Field(min_length=1, max_length=20_000)
    documents: list[DocumentIn] = Field(default_factory=list, max_length=50)
    seed: int | None = None
    demo_fault: DemoFault | None = None

    @field_validator("documents")
    @classmethod
    def unique_ids(cls, v):
        ids = [d.id for d in v]
        if len(ids) != len(set(ids)):
            raise ValueError("document ids must be unique")
        return v


class ReportSummaryOut(BaseModel):
    report_id: str
    case_id: str | None
    run_id: str | None
    version: int
    state: ReportState | None
    created: float
    validator_mode: str
    internal_status: str | None
    independent_validation: Literal["PERFORMED", "NOT_PERFORMED"]
    released: bool
    standalone_approved: bool


class AssessmentOut(BaseModel):
    run_id: str
    refused: bool
    versions: list[str]
    report: dict[str, Any] | None
    independent_validation: Literal["NOT_PERFORMED", "PERFORMED"]


class NoteIn(Strict):
    text: str = Field(min_length=1, max_length=4000)
    kind: Literal["comment", "correction", "information_request"] = "comment"


class StandaloneApprovalIn(Strict):
    acknowledge_not_validated: Literal[True]
    note: str = Field(default="", max_length=4000)


class CaseStartIn(AssessmentIn):
    approval_present: bool = False


class CaseReviewIn(Strict):
    action: Literal["approve", "return"]
    acknowledged: list[str] = Field(default_factory=list)
    reason: str = Field(default="", max_length=2000)
    acknowledge_not_validated: bool = False


class EvidenceSearchIn(Strict):
    query: str = Field(min_length=1, max_length=500)
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    case_id: str | None = None
    document_id: str | None = None
    period: str | None = Field(default=None, pattern=r"^FY\d{4}$")
    k: int = Field(default=8, ge=1, le=50)


class EvidenceHit(BaseModel):
    document_id: str
    page: int
    chunk_no: int
    content: str
    score: float
    keyword_score: float | None = None
    semantic_score: float | None = None


class EvidenceSearchOut(BaseModel):
    query: str
    mode: str
    methods: dict[str, str]
    hits: list[EvidenceHit]


class ErrorOut(BaseModel):
    error: str
    code: str
    correlation_id: str | None = None
    details: list[dict[str, Any]] | None = None


class MeOut(BaseModel):
    sub: str
    name: str
    organisation_id: str
    roles: list[str]
    permissions: list[str]
    auth: str
