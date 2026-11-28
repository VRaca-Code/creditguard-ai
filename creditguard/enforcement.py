"""Deterministic enforcement gateway: UAAS's seven statuses -> CreditGuard's five.

Runs outside any model's control. It reconciles, conservatively:
  * validator availability and response schema (malformed -> hold)
  * payload hash binding (mismatch -> hold)
  * the overall status and every finding's status (the worst of all of them wins; a disagreement
    between them is flagged as an inconsistency, never resolved in favour of release)
  * unknown statuses (-> hold)
  * mandatory coverage: each mandatory category needs at least one performed check (missing -> hold)
  * inconclusive checks (-> investigate, never continue)

The original UAAS status is stored beside the internal one. BLOCK is never remediable by the agent.
Only ``action == "continue_to_review"`` with internal PASS or WARNING can reach human review and release.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

UAAS_STATUSES = ("PASS", "WARN", "FAIL", "BLOCK", "INCONCLUSIVE", "SKIP-NA", "SKIP-ERR")
UAAS_TO_INTERNAL = {
    "PASS": "PASS",
    "WARN": "WARNING",
    "FAIL": "FAIL",
    "BLOCK": "FAIL",
    "INCONCLUSIVE": "INCONCLUSIVE",
    "SKIP-NA": None,          # not shown as a result; listed in coverage
    "SKIP-ERR": "UNAVAILABLE",
}
WORST_FIRST = ["BLOCK", "FAIL", "SKIP-ERR", "WARN", "INCONCLUSIVE", "PASS"]
PERFORMED = {"PASS", "WARN", "FAIL", "BLOCK"}

# The three capabilities the demonstration must show. A report is only releasable when the validator actually
# performed at least one check in each. Category names follow the provisional Interface B contract and must be
# confirmed against the real UAAS contract (docs/TECHNICAL_DEBT.md).
MANDATORY_CATEGORIES = ("source_accuracy", "financial_calculations", "agent_tool_behaviour")


@dataclass
class Decision:
    uaas_status: str | None        # overall status exactly as the validator reported it
    internal_status: str           # PASS | WARNING | FAIL | INCONCLUSIVE | UNAVAILABLE | NOT_PERFORMED
    action: str                    # continue_to_review | remediate | escalate | investigate | hold | standalone_review
    remediable: bool
    warnings_to_acknowledge: list[str] = field(default_factory=list)
    escalate_to: str | None = None
    coverage_not_applicable: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    validator_mode: str = "mock"
    coverage: dict = field(default_factory=dict)  # category -> number of performed checks
    mandatory_gaps: list[str] = field(default_factory=list)   # gaps that hold the report
    optional_gaps: list[str] = field(default_factory=list)    # gaps CreditGuard's policy accepts

    @property
    def releasable(self) -> bool:
        return self.action == "continue_to_review" and self.internal_status in ("PASS", "WARNING")

    def to_dict(self) -> dict:
        return asdict(self)


def overall_status(findings: list[dict]) -> str | None:
    present = {f["status"] for f in findings}
    return next((s for s in WORST_FIRST if s in present), None)


def _schema_problems(raw) -> list[str]:
    """Problems with a validator response under the strict models (Phase 2.2, 3.2). Empty means it parsed."""
    from .validation.schemas import parse_response

    return parse_response(raw)[1]


def item_of(subject) -> str | None:
    """The manifest item a finding is about, from its subject."""
    if not isinstance(subject, dict) or not all(isinstance(v, (str, int)) and not isinstance(v, bool)
                                                for v in subject.values()):
        return None
    if "tool_execution_id" in subject:
        return f"exec:{subject['tool_execution_id']}"
    if "claim_id" in subject:
        return f"claim:{subject['claim_id']}"
    if "calc_id" in subject:
        return f"calc:{subject['calc_id']}"
    if "risk_id" in subject:
        return f"risk:{subject['risk_id']}"
    if "metric" in subject:
        return f"policy:mandatory:{subject['metric']}"
    if subject.get("line") == "Conclusion":
        return "policy:conclusion"
    return None


def manifest_gaps(manifest, findings: list[dict]) -> list[str] | None:
    """Required (item, category) pairs with no performed or inconclusive finding. None if the manifest is malformed."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("required"), list):
        return None
    covered = set()
    for f in findings:  # findings may be unparsed: never hash a value that is not a string
        if not isinstance(f, dict) or f.get("status") not in PERFORMED | {"INCONCLUSIVE"}:
            continue
        item, cat = item_of(f.get("subject")), f.get("category")
        if isinstance(item, str) and isinstance(cat, str):
            covered.add((item, cat))
    gaps, seen = [], set()
    for r in manifest["required"]:
        if not isinstance(r, dict) or not isinstance(r.get("item"), str) or not isinstance(r.get("category"), str):
            return None
        if (r["item"], r["category"]) in seen:
            return None  # a duplicated requirement: the manifest is malformed
        seen.add((r["item"], r["category"]))
        if (r["item"], r["category"]) not in covered:
            gaps.append(f"{r['item']} ({r['category']})")
    return gaps


def decide(outcome, *, retries_used: int, max_retries: int, block_owner: str = "credit-risk-model-owner",
           mandatory: tuple[str, ...] = MANDATORY_CATEGORIES, manifest=None) -> Decision:
    """Fail closed: any error while interpreting a response holds the report instead of raising."""
    try:
        return _decide(outcome, retries_used=retries_used, max_retries=max_retries, block_owner=block_owner,
                       mandatory=mandatory, manifest=manifest)
    except Exception as exc:  # noqa: BLE001 - a response must never crash the service or allow release
        return Decision(None, "UNAVAILABLE", "hold", False, validator_mode=getattr(outcome, "mode", "unknown"),
                        reasons=[f"the validator response could not be interpreted ({type(exc).__name__})"])


def _decide(outcome, *, retries_used: int, max_retries: int, block_owner: str, mandatory: tuple[str, ...],
            manifest) -> Decision:
    from .validation.schemas import classify_gap, parse_response

    def hold(reasons, uaas_status=None, internal="UNAVAILABLE", **kw):
        return Decision(uaas_status, internal, "hold", False, reasons=reasons, validator_mode=outcome.mode, **kw)

    if outcome.mode == "not_performed":
        # Standalone operation: no validator was asked, so there is no validator status to report. This is not a
        # pass and never makes a report releasable as verified; it routes the report to standalone human review.
        return Decision(None, "NOT_PERFORMED", "standalone_review", False, validator_mode="not_performed",
                        reasons=["Independent validation has not been performed. This assessment is "
                                 "decision support for human review only."])
    if not outcome.available or outcome.raw is None:
        return hold([outcome.error or "validator unavailable"])
    raw = outcome.raw
    parsed, problems = parse_response(raw)
    if parsed is None:
        status = raw.get("status") if isinstance(raw, dict) and isinstance(raw.get("status"), str) else None
        return hold(["malformed validator response: " + "; ".join(problems)], status)
    findings = [f.model_dump() for f in parsed.findings]
    overall = parsed.status
    classified = [classify_gap(g, mandatory) for g in parsed.gaps]
    gaps = [g["gap"] for g in classified]
    mandatory_gaps = [g["gap"] for g in classified if g["mandatory"]]
    na = [f["check"] for f in findings if f["status"] == "SKIP-NA"]
    base = {"gaps": gaps, "coverage_not_applicable": na, "mandatory_gaps": mandatory_gaps,
            "optional_gaps": [g["gap"] for g in classified if not g["mandatory"]]}
    if parsed.counts is not None:
        actual = {s: sum(1 for f in findings if f["status"] == s) for s in UAAS_STATUSES}
        if any(parsed.counts.get(s, 0) != actual[s] for s in UAAS_STATUSES):
            return hold(["inconsistent validator response: counts do not match the findings"], overall,
                        internal="INCONCLUSIVE", **base)
    if not outcome.hash_matches:
        return hold(["payload_sha256 does not match the submitted report; result not bound"], overall, **base)
    if overall not in UAAS_STATUSES or overall == "SKIP-NA":
        return hold([f"unknown overall status {overall!r}"], overall, **base)

    worst_finding = overall_status([f for f in findings if f["status"] != "SKIP-NA"])
    candidates = [s for s in (overall, worst_finding) if s and s != "SKIP-NA"]
    worst = next(s for s in WORST_FIRST if s in candidates)
    reasons: list[str] = []
    if worst_finding and worst_finding != overall:
        reasons.append(f"inconsistent validator response: overall {overall} but worst finding {worst_finding}; "
                       f"treated as {worst}")

    coverage = {c: sum(1 for f in findings if f.get("category") == c and f["status"] in PERFORMED)
                for c in mandatory}
    missing = [c for c, n in coverage.items() if n == 0]
    has_inconclusive = any(f["status"] == "INCONCLUSIVE" for f in findings) or overall == "INCONCLUSIVE"

    d = Decision(overall, UAAS_TO_INTERNAL[worst] or "INCONCLUSIVE", "continue_to_review", False,
                 validator_mode=outcome.mode, coverage=coverage, reasons=reasons, **base)
    if worst == "BLOCK":
        d.action, d.escalate_to, d.internal_status = "escalate", block_owner, "FAIL"
        d.reasons += [f["check"] for f in findings if f["status"] == "BLOCK"] or ["overall status BLOCK"]
        return d
    if worst == "FAIL":
        fails = [f for f in findings if f["status"] == "FAIL"]
        d.remediable = bool(fails) and all(f.get("remediable") is True for f in fails)
        d.reasons += [f"{f['check']} ({f.get('finding_id')})" for f in fails] or ["overall status FAIL"]
        if d.remediable and retries_used < max_retries:
            d.action = "remediate"
        else:
            d.action, d.escalate_to = "escalate", block_owner
            if d.remediable:
                d.reasons.append(f"retry limit of {max_retries} reached")
        return d
    if worst == "SKIP-ERR":
        d.action, d.internal_status = "hold", "UNAVAILABLE"
        d.reasons += [f["check"] for f in findings if f["status"] == "SKIP-ERR"] or ["overall status SKIP-ERR"]
        return d
    if missing:
        d.action, d.internal_status = "hold", "INCONCLUSIVE"
        d.reasons.append("mandatory validation coverage missing: " + ", ".join(missing))
        return d
    if mandatory_gaps:
        d.action, d.internal_status = "hold", "INCONCLUSIVE"
        d.reasons.append("the validator did not perform mandatory checks: " + "; ".join(mandatory_gaps[:6]))
        return d
    if manifest is not None:
        gaps = manifest_gaps(manifest, findings)
        if gaps is None:
            d.action, d.internal_status = "hold", "INCONCLUSIVE"
            d.reasons.append("the validation manifest is malformed")
            return d
        if gaps:
            d.action, d.internal_status = "hold", "INCONCLUSIVE"
            d.reasons.append(f"{len(gaps)} mandatory checks have no finding: " + ", ".join(gaps[:6]))
            return d
    if has_inconclusive:
        d.action, d.internal_status = "investigate", "INCONCLUSIVE"
        d.reasons += [f["check"] for f in findings if f["status"] == "INCONCLUSIVE"] or ["overall INCONCLUSIVE"]
    d.warnings_to_acknowledge = [f["finding_id"] for f in findings if f["status"] == "WARN"]
    return d
