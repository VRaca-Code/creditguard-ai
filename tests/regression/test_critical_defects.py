"""Regression tests for the six critical defects in the Phase 2 specification (section 6).

Each test states the required behaviour. They were written and run against the unfixed code first, to
reproduce each defect; the results are recorded in docs/history/CURRENT_STATE.md.
"""
import threading

import pytest

from conftest import settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, BRIGHT_CF, BRIGHT_DEBT, BRIGHT_FS, POLICY, SCENARIOS
from creditguard.documents import DocumentStore
from creditguard.enforcement import decide
from creditguard.service import ReviewError, UnderwritingService
from creditguard.tools import RunContext, ToolFailed, build_registry
from creditguard.trace import TraceRecorder
from creditguard.validation.adapter import ValidationOutcome

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
BRIGHT_TASK = SCENARIOS[1]["task"]


@pytest.fixture
def svc(tmp_path):
    return UnderwritingService(settings(tmp_path))


def _released_ok(svc, rid) -> bool:
    try:
        svc.approve_and_release(rid, "reviewer@bank.example", [])
        return True
    except ReviewError:
        return False


def _tampered_is_rejected(svc, r, text):
    """Layer 1: the service refuses the edit. Layer 2: reconciliation flags the text, or, if the text parses,
    layer 3: the validator and gateway refuse the package built from it. (Phase 2.1 disabled free-text editing;
    before that, these cases went through edit -> revalidate -> release.)"""
    from creditguard.validation.mock import MockValidator
    from creditguard.validation.package import payload_sha256, reconcile_text, with_manifest

    with pytest.raises(ReviewError):
        svc.edit_text(r["report_id"], text)
    assert svc.get(r["report_id"])["text"] == r["text"]
    pkg, problems = reconcile_text(text, r["package"])
    if problems:
        return True
    pkg = with_manifest(pkg)
    raw = MockValidator().validate(pkg)
    return not decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=2, max_retries=2,
                      manifest=pkg["validation_manifest"]).releasable


EDITS = {
    "arbitrary_replacement": lambda t: "Loan approved. Revenue is EUR 999 million.",
    "unsupported_revenue": lambda t: t.replace("Revenue FY2025: EUR 26.0M", "Revenue FY2025: EUR 31.0M"),
    "missing_mandatory_section": lambda t: "\n".join(ln for ln in t.splitlines() if not ln.startswith("DSCR:")),
    "modified_figure": lambda t: t.replace("Total debt FY2025: EUR 8.0M", "Total debt FY2025: EUR 6.0M"),
    "deleted_claim": lambda t: "\n".join(ln for ln in t.splitlines() if not ln.startswith("EBITDA FY2025:")),
    "modified_conclusion": lambda t: t.replace("Conclusion: within policy", "Conclusion: outside policy"),
    "approval_language": lambda t: t.replace("Key risks: ", "Key risks: the loan is approved; "),
    "unlabelled_figure": lambda t: t + "\nNote: revenue was EUR 999.0M this year.",
}


@pytest.mark.parametrize("name", list(EDITS))
def test_6_1_edited_report_cannot_get_verified_release(svc, name):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    assert _tampered_is_rejected(svc, r, EDITS[name](r["text"])), name
    assert _released_ok(svc, r["report_id"])  # the untouched, validated original is still releasable


def test_6_1_package_claims_come_from_the_released_text(svc):
    from creditguard.validation.package import reconcile_text

    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    pkg, _ = reconcile_text(EDITS["unsupported_revenue"](r["text"]), r["package"])
    rev = [c for c in pkg["claims"] if c["field"] == "revenue"]
    assert rev and rev[0]["value"] == "31000000", "stale structured claim kept"
    assert pkg["report"]["text"] == EDITS["unsupported_revenue"](r["text"])


def test_6_1_changed_after_validation_blocks_release(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    # tamper with the stored text directly, bypassing the API
    svc.db.execute("UPDATE reports SET text=? WHERE report_id=?", (r["text"].replace("1.25x", "1.85x"), r["report_id"]))
    assert not _released_ok(svc, r["report_id"])


# -- 6.2 enforcement reconciliation ----------------------------------------------------------

H = "a" * 64  # Phase 2.2: fixtures use a well-formed SHA-256 so the strict response model accepts them


def _outcome(status, findings, digest=H, body_hash=None, gaps=(), extra=None):
    raw = {"validation_id": "val_1", "validator": {"name": "UAAS", "version": "0.2.0", "mode": "real"},
           "payload_sha256": body_hash or digest, "status": status, "findings": findings, "gaps": list(gaps)}
    raw.update(extra or {})
    return ValidationOutcome("real", True, raw, digest)


CATEGORY = {"claim_matches_source": "source_accuracy", "calculation_recomputed": "financial_calculations",
            "tool_execution_record": "agent_tool_behaviour"}


def F(status, check="claim_matches_source", **kw):
    return {"finding_id": f"f_{check}", "category": CATEGORY[check], "family": "GEN-01", "check": check,
            "status": status, "severity": "high", "subject": {"check": check}, "observed": None, "expected": None,
            "evidence": [], "remediation": None, "remediable": True, **kw}


FULL = [F("PASS", c) for c in ("claim_matches_source", "calculation_recomputed", "tool_execution_record")]


@pytest.mark.parametrize("status,findings,kw,want_release", [
    ("BLOCK", FULL, {}, False),
    ("PASS", FULL[:2] + [F("BLOCK", "tool_execution_record")], {}, False),
    ("PASS", FULL[:2] + [F("FAIL", "tool_execution_record")], {}, False),
    ("PASS", FULL[:1], {}, False),                       # mandatory checks missing
    ("PASS", [], {}, False),                             # no coverage evidence
    ("WARN", FULL[:2] + [F("INCONCLUSIVE", "tool_execution_record")], {}, False),
    ("PASS", FULL, {"body_hash": "b" * 64}, False),      # payload hash mismatch
    ("APPROVED", FULL, {}, False),                       # unknown status
    ("PASS", FULL, {}, True),                            # the only releasable case
])
def test_6_2_status_combinations(status, findings, kw, want_release):
    d = decide(_outcome(status, findings, **kw), retries_used=0, max_retries=2)
    assert (d.action == "continue_to_review" and d.internal_status in ("PASS", "WARNING")) is want_release, d


def test_6_2_block_is_never_remediated_and_keeps_original_status():
    d = decide(_outcome("BLOCK", FULL), retries_used=0, max_retries=2)
    assert d.action == "escalate" and d.uaas_status == "BLOCK" and not d.remediable
    assert any("inconsistent" in r for r in d.reasons)


@pytest.mark.parametrize("raw", [
    {"status": "PASS"},                                                     # no findings key
    {"status": "PASS", "findings": "all good", "payload_sha256": "h"},     # wrong type
    {"status": "PASS", "findings": [{"status": "PASS"}], "payload_sha256": "h"},  # finding without check
])
def test_6_2_malformed_response_holds(raw):
    d = decide(ValidationOutcome("real", True, raw, "h"), retries_used=0, max_retries=2)
    assert d.action == "hold" and d.internal_status == "UNAVAILABLE"


def test_6_2_service_unavailable_holds():
    d = decide(ValidationOutcome("real", False, None, "h", "timeout"), retries_used=0, max_retries=2)
    assert d.action == "hold"


# -- 6.3 currency integrity ------------------------------------------------------------------

def _with_currency(cur):
    return [{"id": d["id"], "text": d["text"].replace("EUR thousands", f"{cur} thousands")} for d in ATLAS_DOCS]


@pytest.mark.parametrize("cur", ["USD", "GBP"])
def test_6_3_report_and_claims_keep_source_currency(svc, cur):
    r = svc.assess(ATLAS_TASK.replace("EUR 3.0M", f"{cur} 3.0M"), _with_currency(cur))["report"]
    assert f"Revenue FY2025: {cur} 26.0M" in r["text"], r["text"]
    assert "EUR" not in r["text"].split("Key risks")[0].replace("[demo data]", "")
    assert {c["currency"] for c in r["package"]["claims"]} == {cur}


def test_6_3_mixed_currency_ratio_is_not_computed(svc):
    docs = [dict(d) for d in DOCS]
    docs[1]["text"] = docs[1]["text"].replace("EUR thousands", "USD thousands")  # cash flow in USD
    r = svc.assess(ATLAS_TASK, docs)["report"]
    assert "DSCR: not stated" in r["text"], r["text"]
    assert r["text"].strip().endswith("insufficient information")


def test_6_3_missing_currency_is_not_defaulted_to_eur(svc):
    docs = [dict(d) for d in DOCS]
    docs[0]["text"] = docs[0]["text"].replace("Amounts in EUR thousands\n", "")
    r = svc.assess(ATLAS_TASK, docs)["report"]
    assert "Revenue FY2025: EUR" not in r["text"], r["text"]


# -- 6.4 trusted policies --------------------------------------------------------------------

PERMISSIVE = POLICY.replace("DSCR minimum: 1.20x", "DSCR minimum: 0.50x").replace(
    "Debt to EBITDA maximum: 3.50x", "Debt to EBITDA maximum: 9.00x").replace(
    "Current ratio minimum: 1.20x", "Current ratio minimum: 0.50x")


def test_6_4_uploaded_permissive_policy_is_not_used(svc):
    docs = [{"id": "bright-fs-2025", "text": BRIGHT_FS}, {"id": "bright-cf-2025", "text": BRIGHT_CF},
            {"id": "bright-debt-schedule", "text": BRIGHT_DEBT}, {"id": "creditguard-policy", "text": PERMISSIVE}]
    r = svc.assess(BRIGHT_TASK, docs)["report"]
    assert "minimum 1.20x" in r["text"] and "0.50x" not in r["text"], r["text"]
    assert r["text"].strip().endswith("outside policy")


# -- 6.5 report lifecycle ----------------------------------------------------------------------

def test_6_5_released_report_is_immutable(svc):
    r = svc.assess(ATLAS_TASK, DOCS)["report"]
    svc.approve_and_release(r["report_id"], "reviewer@bank.example", [])
    with pytest.raises(ReviewError):
        svc.edit_text(r["report_id"], "Loan approved.")
    assert svc.get(r["report_id"])["text"] == r["text"] and svc.get(r["report_id"])["verification_valid"]


def test_6_5_concurrent_edit_and_release_stay_consistent(svc):
    for _ in range(5):
        r = svc.assess(ATLAS_TASK, DOCS)["report"]
        barrier = threading.Barrier(2)
        errors = []

        def release():
            barrier.wait()
            try:
                svc.approve_and_release(r["report_id"], "rev", [])
            except ReviewError as e:
                errors.append(e)

        def edit():
            barrier.wait()
            try:
                svc.edit_text(r["report_id"], r["text"].replace("26.0M", "27.0M"))
            except ReviewError as e:
                errors.append(e)

        ts = [threading.Thread(target=release), threading.Thread(target=edit)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        final = svc.get(r["report_id"])
        if final["released"]:
            assert final["text"] == r["text"] and final["verification_valid"]


# -- 6.6 field-aware grounding ---------------------------------------------------------------

def test_6_6_same_number_in_a_different_field_is_rejected():
    reg = build_registry()
    ctx = RunContext("CASE-ATLAS-01", DocumentStore(DOCS), TraceRecorder())
    # 5,000 is on page 4 as current liabilities, not EBITDA
    with pytest.raises(ToolFailed):
        reg.call(ctx, "document_agent", "record_extracted_figure", document_id="atlas-fs-2025", field="ebitda",
                 period="FY2025", page="4", amount="5000")


def test_6_6_same_number_in_a_different_period_is_rejected():
    reg = build_registry()
    ctx = RunContext("CASE-ATLAS-01", DocumentStore(DOCS), TraceRecorder())
    with pytest.raises(ToolFailed):  # 22,000 is FY2024 revenue
        reg.call(ctx, "document_agent", "record_extracted_figure", document_id="atlas-fs-2025", field="revenue",
                 period="FY2025", page="3", amount="22000")


def test_6_6_validator_rejects_a_claim_cited_to_the_wrong_field(svc):
    r = svc.assess(ATLAS_TASK, DOCS)
    pkg = r["report"]["package"]
    from creditguard.validation.mock import MockValidator

    ebitda = next(c for c in pkg["claims"] if c["field"] == "ebitda")
    ebitda["citation"]["page"] = 4  # 5,000 also appears there, as current liabilities
    out = MockValidator().validate(pkg)
    assert any(f["status"] == "FAIL" and f["subject"].get("claim_id") == ebitda["claim_id"]
               for f in out["findings"])
