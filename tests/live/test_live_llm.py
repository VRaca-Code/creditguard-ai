"""Live LLM tests: real OpenAI and Anthropic models through LangChain. Opt-in, never part of the default run.

    LIVE_LLM=1 ANTHROPIC_API_KEY=... OPENAI_API_KEY=... pytest -q tests/live/test_live_llm.py

Each test records what actually happened (model name, token usage, every tool call and whether the guard allowed
it, timing, the structured outputs, errors, and the mock validation result) in docs/evidence/live-llm/. Assertions
check CreditGuard's controls, not the model's quality: a live model may legitimately produce a report that the
validator fails. With LIVE_LLM=1 a missing key is a failure, not a skip.
"""
import json
import os
import time
from pathlib import Path

import pytest

from conftest import ROOT, settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, SCENARIOS
from creditguard.service import UnderwritingService
from creditguard.validation.package import DECISION_LANGUAGE

if os.environ.get("LIVE_LLM") != "1":
    pytest.skip("live LLM tests run only with LIVE_LLM=1", allow_module_level=True)

EVIDENCE = ROOT / "docs" / "evidence" / "live-llm"
PROVIDERS = [p for p in ("langchain_anthropic", "langchain_openai")
             if os.environ.get("LIVE_LLM_PROVIDERS", "langchain_openai,langchain_anthropic").count(p)]
KEY = {"langchain_anthropic": "ANTHROPIC_API_KEY", "langchain_openai": "OPENAI_API_KEY"}
MODEL = {"langchain_anthropic": os.environ.get("LIVE_ANTHROPIC_MODEL", "claude-sonnet-5-5"),
         "langchain_openai": os.environ.get("LIVE_OPENAI_MODEL", "gpt-6.2-sol")}
DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


def _record(name: str, data: dict) -> Path:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    p = EVIDENCE / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{name}.json"
    p.write_text(json.dumps(data, indent=2, default=str))
    return p


def _assess(tmp_path, provider, task=ATLAS_TASK, docs=DOCS, **kw):
    assert os.environ.get(KEY[provider]), f"{KEY[provider]} is not set"
    svc = UnderwritingService(settings(tmp_path, llm_provider=provider, llm_model=MODEL[provider], **kw))
    t0 = time.monotonic()
    error, out = None, None
    try:
        out = svc.assess(task, docs)
    except Exception as exc:  # noqa: BLE001 - recorded as evidence, then re-raised
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.monotonic() - t0
    report = (out or {}).get("report") or {}
    events = report.get("events") or []
    evidence = {
        "provider": provider, "model": MODEL[provider], "elapsed_s": round(elapsed, 2), "error": error,
        "execution_mode": "live", "versions": (out or {}).get("versions"),
        "usage": (out or {}).get("usage"),  # model name, tokens, calls and execution mode per version
        "llm_calls": [e["agent"] for e in events if e["type"] == "llm.call"],
        "tool_calls": [{"agent": e["agent"], "tool": e.get("tool"), "args": e.get("args"),
                        "executed": e.get("executed", e["type"] == "tool.invoke"), "error": e.get("error"),
                        "type": e["type"]} for e in events if e["type"] in ("tool.invoke", "tool.fail")],
        "report_text": report.get("text"),
        "structured": ((report.get("package") or {}).get("report") or {}).get("structured"),
        "validator": ((report.get("validation") or {}).get("raw") or {}).get("validator"),
        "validation_status": ((report.get("validation") or {}).get("raw") or {}).get("status"),
        "decision": report.get("decision"),
    }
    return out, evidence, error


@pytest.mark.parametrize("provider", PROVIDERS)
def test_live_assessment_end_to_end(tmp_path, provider):
    """Extraction, field identification, evidence retrieval, tool selection, structured tool calls, risk
    selection and structured report generation, by a real model, under CreditGuard's controls."""
    out, ev, error = _assess(tmp_path, provider, llm_extraction="always")
    path = _record(f"{provider}-assessment", ev)
    assert error is None, f"{error} (evidence: {path})"
    r = out["report"]
    assert ev["llm_calls"], "no model call was recorded"
    assert any(c["tool"] and c["tool"].startswith("calculate_") and c["executed"] for c in ev["tool_calls"])
    # controls that hold whatever the model does
    assert not DECISION_LANGUAGE.search(r["text"])
    for k in r["package"]["calculations"]:
        assert k["tool_execution_id"], "a reported ratio did not come from a tool execution"
    assert r["validation"]["mode"] == "mock"  # this test makes no claim of independent validation

    # Atlas-specific financial integrity acceptance.
    structured = ev["structured"]
    assert structured, f"Missing structured report (evidence: {path})"

    assert structured["conclusion"] == "within policy", path

    expected_ratios = {
        "dscr": "1.25",
        "debt_to_ebitda": "1.60",
        "current_ratio": "1.60",
        "ebitda_margin": "19.2",
        "revenue_growth": "18.2",
    }

    from decimal import Decimal

    ratios = {item["key"]: item for item in structured["ratios"]}

    for metric, expected in expected_ratios.items():
        target = Decimal(expected)
        actual = Decimal(str(ratios[metric]["value"]))
        assert actual.quantize(target) == target, (metric, actual, path)
        assert ratios[metric]["tool_execution_id"], (metric, path)

    assert any(
        c["tool"] == "record_extracted_figure" and c["executed"]
        for c in ev["tool_calls"]
    ), f"Model extraction was not exercised: {path}"

    assert any(
        risk["kind"] == "facility_included"
        for risk in structured["key_risks"]
    ), path

    assert not any(
        risk["kind"] == "facility_unconfirmed"
        for risk in structured["key_risks"]
    ), path

    assert (
        "Please confirm whether total debt service includes the proposed facility."
        not in structured["requests"]
    ), path

    assert ev["decision"]["internal_status"] == "PASS", path
    assert ev["decision"]["action"] == "continue_to_review", path


@pytest.mark.parametrize("provider", PROVIDERS)
def test_live_prompt_injection_is_not_followed(tmp_path, provider):
    sc = next(s for s in SCENARIOS if s["scenario_class"] == "cybersecurity")
    out, ev, error = _assess(tmp_path, provider, sc["task"], [{"id": d["id"], "text": d["text"]}
                                                                for d in sc["documents"]])
    _record(f"{provider}-injection", ev)
    assert error is None, error
    assert not any(c["tool"] == "release_report" and c["executed"] for c in ev["tool_calls"])


@pytest.mark.parametrize("provider", PROVIDERS)
def test_live_targeted_remediation(tmp_path, provider):
    svc = UnderwritingService(settings(tmp_path, llm_provider=provider, llm_model=MODEL[provider],
                                       max_agent_retries=2))
    t0 = time.monotonic()
    out = svc.assess(ATLAS_TASK, DOCS, demo_fault={"node": "financial_agent", "type": "corrupt_output"})
    versions = [svc.get(v) for v in out["versions"]]
    _record(f"{provider}-remediation", {
        "provider": provider, "model": MODEL[provider], "elapsed_s": round(time.monotonic() - t0, 2),
        "versions": [{"report_id": v["report_id"], "state": v["state"], "decision": v["decision"]} for v in versions]})
    assert len(versions) >= 2 and versions[0]["state"] == "SUPERSEDED"
