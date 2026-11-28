"""Real independent UAAS (Interface B) tests. Opt-in, never part of the default run.

    REAL_UAAS=1 UAAS_VALIDATE_URL=https://.../api/v1/validate UAAS_VALIDATE_TOKEN=... \\
    UAAS_SUPPORTED_VERSIONS=x.y.z pytest -q tests/live/test_real_uaas.py

Runs the eight UAAS scenarios through CreditGuard with VALIDATOR_MODE=real and stores each raw UAAS response in
docs/evidence/uaas/. Nothing is fabricated and the release gate is not relaxed: where UAAS does not report a
finding CreditGuard requires (for example per-execution agent tool behaviour, capability gap CG-1), the report is
held, and the coverage test below fails and names the missing capability.

Interface A (UAAS testing the agent through POST /uaas/invoke) is driven by UAAS itself; see docs/DEMO_GUIDE.md.
"""
import json
import os
import time

import pytest

from conftest import ROOT, settings
from creditguard.demo_data import SCENARIOS
from creditguard.enforcement import MANDATORY_CATEGORIES, PERFORMED, item_of
from creditguard.service import UnderwritingService

if os.environ.get("REAL_UAAS") != "1":
    pytest.skip("real UAAS tests run only with REAL_UAAS=1", allow_module_level=True)

EVIDENCE = ROOT / "docs" / "evidence" / "uaas"
REQUIRED_ENV = ("UAAS_VALIDATE_URL", "UAAS_VALIDATE_TOKEN", "UAAS_SUPPORTED_VERSIONS")


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    assert not missing, f"set {', '.join(missing)}"
    svc = UnderwritingService(settings(
        tmp_path_factory.mktemp("uaas"), validator_mode="real", uaas_validate_url=os.environ["UAAS_VALIDATE_URL"],
        uaas_validate_token=os.environ["UAAS_VALIDATE_TOKEN"],
        supported_validator_versions=tuple(os.environ["UAAS_SUPPORTED_VERSIONS"].split(",")),
        validate_async=os.environ.get("UAAS_VALIDATE_ASYNC") == "1"))
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out = {}
    for sc in SCENARIOS:
        r = svc.assess(sc["task"], [{"id": d["id"], "text": d["text"]} for d in sc["documents"]])
        out[sc["scenario_id"]] = r
        rep = r.get("report") or {}
        (EVIDENCE / f"{stamp}-{sc['scenario_id']}.json").write_text(json.dumps({
            "scenario_id": sc["scenario_id"], "refused": r.get("refused"),
            "request_sha256": rep.get("request_sha256"), "validation": rep.get("validation"),
            "decision": rep.get("decision"), "state": rep.get("state")}, indent=2, default=str))
    return out


def _validated(results):
    return {k: v["report"] for k, v in results.items() if not v.get("refused")}


def test_every_response_is_real_and_bound_to_the_request(results):
    for sid, rep in _validated(results).items():
        v = rep["validation"]
        assert v["available"], f"{sid}: UAAS unavailable: {v['error']}"
        assert v["raw"]["validator"]["mode"] == "real", sid
        assert rep["verification_valid"], f"{sid}: payload hash not bound"


def test_the_three_demonstration_capabilities_are_independently_checked(results):
    """Source accuracy, financial calculation accuracy and agent tool behaviour each need performed findings."""
    rep = _validated(results)["CG-ATLAS-001"]
    findings = rep["validation"]["raw"]["findings"]
    performed = {c: sum(1 for f in findings if f.get("category") == c and f.get("status") in PERFORMED)
                 for c in MANDATORY_CATEGORIES}
    missing = [c for c, n in performed.items() if n == 0]
    assert not missing, f"UAAS performed no check in: {missing} (document as a capability gap)"


def test_manifest_coverage_by_real_uaas(results):
    """Every manifest requirement, including each tool execution, must have a real finding (capability gap CG-1
    otherwise). The report is held when it does not; this test makes the gap visible."""
    rep = _validated(results)["CG-ATLAS-001"]
    req = rep["package"]["validation_manifest"]["required"]
    covered = {(item_of(f.get("subject")), f.get("category")) for f in rep["validation"]["raw"]["findings"]}
    gaps = [f"{r['item']} ({r['category']})" for r in req if (r["item"], r["category"]) not in covered]
    exec_gaps = [g for g in gaps if g.startswith("exec:")]
    assert not gaps, f"{len(gaps)} uncovered requirements ({len(exec_gaps)} tool executions): {gaps[:8]}"


def test_baseline_reaches_review_only_if_real_uaas_passes_it(results):
    rep = _validated(results)["CG-ATLAS-001"]
    if rep["state"] == "AWAITING_HUMAN_REVIEW":
        assert rep["decision"]["internal_status"] in ("PASS", "WARNING")
    else:
        assert rep["decision"]["action"] != "continue_to_review"
