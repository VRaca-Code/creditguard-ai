"""What each API operation does, independent of the web framework. FastAPI routes are thin wrappers around these
functions; the tests call them directly."""
from __future__ import annotations

from ..security.identity import Principal
from . import schemas


def scope(principal: Principal, identity_enabled: bool) -> str | None:
    """The organisation a caller may see: their own with demo/oidc identity, everything in legacy mode."""
    return principal.org if identity_enabled else None


def me(principal: Principal) -> schemas.MeOut:
    from ..security.identity import PERMISSIONS

    return schemas.MeOut(sub=principal.sub, name=principal.name, organisation_id=principal.org,
                         roles=sorted(principal.roles), auth=principal.method,
                         permissions=sorted(p for p in PERMISSIONS if principal.can(p)))


def assess(service, principal: Principal, body: schemas.AssessmentIn) -> schemas.AssessmentOut:
    if body.demo_fault is not None and not principal.can("fault.inject"):
        from .security import Forbidden

        raise Forbidden("Your role does not allow fault injection.")
    out = service.assess(body.task, [d.model_dump() for d in body.documents],
                         demo_fault=body.demo_fault.model_dump(exclude_none=True) if body.demo_fault else None,
                         seed=body.seed, organisation_id=principal.org, prepared_by=principal.sub)
    r = out.get("report")
    return schemas.AssessmentOut(run_id=out["run_id"], refused=out["refused"], versions=out["versions"], report=r,
                                 independent_validation=_iv(r) if r else "NOT_PERFORMED")


def _iv(r: dict) -> str:
    return "PERFORMED" if (r["validation"]["mode"] == "real" and r.get("verification_valid")) else "NOT_PERFORMED"


def summary(r: dict) -> schemas.ReportSummaryOut:
    return schemas.ReportSummaryOut(
        report_id=r["report_id"], case_id=r.get("case_id"), run_id=r.get("run_id"), version=r["version"],
        state=r.get("state"), created=r["created"], validator_mode=r["validation"]["mode"],
        internal_status=(r.get("decision") or {}).get("internal_status"), independent_validation=_iv(r),
        released=bool(r.get("released")), standalone_approved=r.get("state") == "STANDALONE_APPROVED")


def list_reports(service, org, *, limit=50, offset=0, state=None, case_id=None) -> list[schemas.ReportSummaryOut]:
    return [summary(r) for r in service.list(limit=limit, org=org, offset=offset, state=state, case_id=case_id)]


def get_report(service, org, report_id: str) -> dict:
    r = service.get(report_id, org=org)
    if r is None:
        raise KeyError(report_id)
    return r


def add_note(service, principal: Principal, org, report_id: str, body: schemas.NoteIn) -> dict:
    get_report(service, org, report_id)  # 404 for another organisation's report
    return service.add_commentary(report_id, principal.name, body.text, True, kind=body.kind)


def approve_standalone(service, principal: Principal, org, report_id: str, body: schemas.StandaloneApprovalIn,
                       identity_enabled: bool) -> dict:
    get_report(service, org, report_id)
    return service.approve_standalone(report_id, principal.name, acknowledge_not_validated=body.acknowledge_not_validated,
                                      authenticated=True, reviewer_id=principal.sub if identity_enabled else None,
                                      org=org, note=body.note)


def evidence_export(service, principal: Principal, org, report_id: str) -> dict:
    from ..evidence import build_evidence

    r = get_report(service, org, report_id)
    versions = [v for v in service.run_versions(r["run_id"]) if v.get("organisation_id") == r.get("organisation_id")]
    return build_evidence(r, versions, generated_by=principal.sub)


def evidence_search(service, principal: Principal, body: schemas.EvidenceSearchIn) -> schemas.EvidenceSearchOut:
    from ..persistence import retrieval
    from ..persistence.embeddings import build_embedder

    out = retrieval.search(service.db, principal.org, body.query, mode=body.mode, k=body.k,
                           embedder=build_embedder(service.s.embedding_provider), case_id=body.case_id,
                           document_id=body.document_id, period=body.period)
    return schemas.EvidenceSearchOut(query=out["query"], mode=out["mode"], methods=out["methods"],
                                     hits=[schemas.EvidenceHit(**{k: h.get(k) for k in schemas.EvidenceHit.model_fields})
                                           for h in out["hits"]])


def case_kwargs(principal: Principal, body: schemas.CaseStartIn) -> dict:
    if body.demo_fault is not None and not principal.can("fault.inject"):
        from .security import Forbidden

        raise Forbidden("Your role does not allow fault injection.")
    return {"seed": body.seed, "approval_present": body.approval_present,
            "demo_fault": body.demo_fault.model_dump(exclude_none=True) if body.demo_fault else None,
            "organisation_id": principal.org, "prepared_by": principal.sub}


def review_answer(principal: Principal, body: schemas.CaseReviewIn) -> dict:
    """The resume payload for the human-review interrupt: identity always from the verified token."""
    return {"action": body.action, "acknowledged": body.acknowledged, "reason": body.reason,
            "reviewer": principal.name, "reviewer_id": principal.sub, "authenticated": True,
            "acknowledge_not_validated": body.acknowledge_not_validated}
