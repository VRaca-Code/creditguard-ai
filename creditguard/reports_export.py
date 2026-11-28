"""Report export: JSON (the canonical record) and PDF (rendered from the same record).

The PDF prints exactly the validated report text, the structured figures and ratios, and the validation and review
records of that version. It adds no financial statement of its own. Its validation banner states what actually
happened: "Validated by UAAS" only for a real, available UAAS result bound to this exact version; otherwise it
says mock, unavailable or not validated.
"""
from __future__ import annotations

import io
import json

from .evidence import _iso, independent_validation_status



def validation_banner(r: dict) -> str:
    v = r.get("validation") or {}
    raw = v.get("raw") if isinstance(v.get("raw"), dict) else {}
    validator = raw.get("validator") if isinstance(raw.get("validator"), dict) else {}
    dec = r.get("decision") or {}
    if v.get("mode") == "real" and v.get("available") and validator.get("mode") == "real" and r.get("verification_valid"):
        return (f"Validated by UAAS {validator.get('version')} (validation {raw.get('validation_id')}): "
                f"{dec.get('uaas_status')} -> {dec.get('internal_status')}")
    if v.get("mode") == "mock":
        return (f"Independent validation: Not performed. Mock validation, not UAAS (internal development check "
                f"only): {dec.get('internal_status')}. Not independent validation.")
    if v.get("mode") == "not_performed":
        tail = (" Approved by a human reviewer as decision support (not independently validated)."
                if r.get("state") == "STANDALONE_APPROVED" else " Awaiting human review.")
        return "Independent validation: Not performed." + tail
    return f"Not validated by UAAS: {dec.get('internal_status')} ({(dec.get('reasons') or [''])[0]})"


def export_json(r: dict) -> dict:
    pkg = r.get("package") or {}
    return {
        "report_id": r["report_id"], "case_id": r["case_id"], "run_id": r["run_id"], "version": r["version"],
        "state": r.get("state"), "validation_banner": validation_banner(r), "text": r["text"],
        "structured": (pkg.get("report") or {}).get("structured"), "claims": pkg.get("claims"),
        "calculations": pkg.get("calculations"), "policy": pkg.get("policy"),
        "validation": r.get("validation"), "decision": r.get("decision"), "verification_valid": r.get("verification_valid"),
        "payload_sha256": r.get("verified_sha256"), "remediation": r.get("remediation"),
        "review": r.get("review"), "commentary": r.get("commentary"),
        "state_history": r.get("state_history"), "synthetic_demo_data": True,
        "independent_validation": independent_validation_status(r),
        "standalone_review": r.get("standalone_review"),
        "designation": designation(r),
        "sections": report_sections(r),
    }


def designation(r: dict) -> str:
    """The only labels a report can carry. A verified designation needs a real, bound UAAS result and a release."""
    if r.get("state") == "RELEASED" and (r.get("validation") or {}).get("mode") == "real" and r.get("verification_valid"):
        return "RELEASED_AFTER_INDEPENDENT_VALIDATION"
    if r.get("state") == "STANDALONE_APPROVED":
        return "HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED"
    if r.get("state") == "RELEASED":
        return "RELEASED_DEVELOPMENT_MOCK_NOT_INDEPENDENTLY_VALIDATED"
    return "DRAFT_DECISION_SUPPORT_NOT_INDEPENDENTLY_VALIDATED"


SECTION_TITLES = (
    "Report identification", "Independent validation status", "Executive summary", "Borrower and case",
    "Credit request", "Source documents", "Extracted financial figures", "Source provenance",
    "Financial ratios and calculations", "Credit policy context", "Policy observations", "Key risks",
    "Stress testing", "Data gaps and limitations", "Agent execution", "Tool execution", "Errors and retries",
    "Human review", "Lifecycle and audit trail", "Decision-support disclaimer",
)


def report_sections(r: dict) -> list[dict]:
    """The 20 report sections, each rendered only from the stored record of this version. No section adds a
    financial statement of its own; where the record holds nothing, the section says so."""
    pkg = r.get("package") or {}
    st = (pkg.get("report") or {}).get("structured") or {}
    usage, dec = r.get("usage") or {}, r.get("decision") or {}
    tools = pkg.get("tool_executions") or []
    iv = independent_validation_status(r)
    text_lines = (r.get("text") or "").splitlines()
    pol = pkg.get("policy") or {}
    failed = [t for t in tools if t.get("status") != "succeeded"]
    errors_and_retries = [f"{t.get('execution_id')} {t.get('tool_id')} by {t.get('calling_agent')}: "
                          f"{t.get('status')} ({t.get('error')})" for t in failed]
    if dec.get("internal_status") in ("FAIL", "INCONCLUSIVE", "UNAVAILABLE"):
        errors_and_retries.append(f"Enforcement: {dec.get('internal_status')} / {dec.get('action')}: "
                                  + "; ".join(dec.get("reasons") or []))
    if r.get("parent_id"):
        errors_and_retries.append(f"This is version {r.get('version')}; it supersedes {r.get('parent_id')}.")
    errors_and_retries = errors_and_retries or ["No errors or retries recorded."]
    review_bits = []
    if r.get("standalone_review"):
        sr = r["standalone_review"]
        review_bits.append(f"Approved as standalone decision support by {sr.get('reviewer')} "
                           f"(authenticated: {sr.get('authenticated')}). {sr.get('label')}")
    if r.get("review"):
        rv = r["review"]
        review_bits.append(f"Released by {rv.get('reviewer')} (authenticated: {rv.get('authenticated')}).")
    kinds = {"comment": "Comment", "correction": "Correction", "information_request": "Additional information requested"}
    review_bits += [f"{kinds.get(c.get('kind'), 'Comment')} (not validated), {c['author']}: {c['text']}"
                    for c in r.get("commentary") or []]
    content = [
        [f"Report {r.get('report_id')}, case {r.get('case_id')}, run {r.get('run_id')}, version {r.get('version')}, "
         f"state {r.get('state')}. Designation: {designation(r)}. Synthetic demonstration data."],
        [validation_banner(r)] if validation_banner(r).startswith(iv["statement"]) else
        [iv["statement"], validation_banner(r)],
        [text_lines[0] if text_lines else "No report text.",
         f"Conclusion: {st.get('conclusion') or 'not stated'}"],
        [f"Company: {st.get('company') or 'not stated'}; period {st.get('period') or 'not stated'}; "
         f"reporting currency {st.get('currency') or 'not stated'}."],
        [f"Requests recorded: {st.get('requests')}" if st.get("requests") else
         "No facility request details are recorded beyond the underwriting task."],
        [f"{d.get('document_id')}: period {d.get('period')}, {d.get('unit_header') or 'units not stated'}, "
         f"sha256 {str(d.get('sha256'))[:16]}..." for d in pkg.get("documents") or []] or ["No documents."],
        [ln for ln in text_lines[1:] if ln and not ln.split(":")[0] in
         ("DSCR", "Debt to EBITDA", "Current ratio", "EBITDA margin", "Revenue growth", "Key risks", "Data gaps",
          "Conclusion")] or ["No figures."],
        [f"{c.get('claim_id')} {c.get('field')} {c.get('period')}: {(c.get('citation') or {}).get('document_id')} "
         f"p.{(c.get('citation') or {}).get('page')}, excerpt \"{(c.get('citation') or {}).get('excerpt')}\""
         for c in pkg.get("claims") or []] or ["No claims."],
        [f"{k.get('calc_id')} {k.get('metric')} = {k.get('result')} {k.get('unit')} ({k.get('formula_id')}, "
         f"tool execution {k.get('tool_execution_id')})" for k in pkg.get("calculations") or []] or
        ["No calculations."],
        [f"Policy {pol.get('policy_id')} version {pol.get('version')}; thresholds {pol.get('thresholds')}; "
         f"mandatory calculations {pol.get('mandatory_calculations')}."] if pol else ["No policy was applied."],
        [ln for ln in text_lines if "policy" in ln.lower() and ln.split(":")[0] in
         ("DSCR", "Debt to EBITDA", "Current ratio")] + [f"Observation: {st.get('conclusion')}"],
        [f"{k.get('risk_id')}: {k.get('statement')}" if isinstance(k, dict) else str(k)
         for k in st.get("key_risks") or []] or ["None recorded."],
        ["Stress scenarios are run on demand in the Stress Testing workspace and are not part of this report "
         "record."],
        ["; ".join(g.get("statement") or str(g) if isinstance(g, dict) else str(g) for g in st.get("data_gaps") or [])
         or "No data gaps recorded.",
         "Decision support only; synthetic data; independent validation status as stated in section 2."],
        [f"Orchestrator {usage.get('orchestrator')}; model provider {usage.get('llm_provider')}, model "
         f"{usage.get('llm_model')}, execution mode {usage.get('execution_mode')}; prompt version "
         f"{usage.get('prompt_version')}; LLM calls {usage.get('llm_calls')}."],
        [f"{len(tools)} tool executions recorded; {len(failed)} failed or blocked; total tool time "
         f"{round(sum(t.get('duration_ms') or 0 for t in tools), 3)} ms."],
        errors_and_retries,
        review_bits or ["Not yet reviewed."],
        [f"{h['state']} by {h['by']} at {_iso(h.get('at'))}" for h in r.get("state_history") or []],
        ["CreditGuard makes no lending decision. This report is non-binding decision support for a human "
         "underwriter, who decides."],
    ]
    return [{"number": i + 1, "title": t, "content": c} for i, (t, c) in enumerate(zip(SECTION_TITLES, content))]


def export_pdf(r: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"CreditGuard AI report {r['report_id']}")
    st = getSampleStyleSheet()
    body, h = st["BodyText"], st["Heading2"]
    body.fontSize = 10
    E = lambda s: escape(str(s))  # noqa: E731
    out = [Paragraph("CreditGuard AI: corporate credit assessment (non-binding)", st["Title"]),
           Paragraph(f"<b>{E(validation_banner(r))}</b>", body), Spacer(1, 3 * mm),
           Paragraph("Report as produced", h)]
    out += [Paragraph(E(ln), body) for ln in r["text"].splitlines()]
    for sec in report_sections(r):
        out.append(Paragraph(E(f"{sec['number']}. {sec['title']}"), h))
        out += [Paragraph(E(line), body) for line in sec["content"]]
    doc.build(out)
    return buf.getvalue()


def _table(rows, Table, TableStyle, colors):
    t = Table(rows, repeatRows=1)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f2440")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]))
    return t


def dumps(obj) -> bytes:
    return json.dumps(obj, indent=2, default=str).encode()
