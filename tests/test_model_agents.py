"""The model path, tested with a scripted model (no network). Real providers' wire formats are tested below too."""
import json

import pytest

import creditguard.workflow as workflow
from conftest import AUTH, call, invoke_body, settings
from creditguard.app import create_app
from creditguard.config import ConfigError, Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, POLICY, SCENARIOS
from creditguard.llm import AnthropicProvider, LLMError, OpenAICompatibleProvider, ToolCall
from creditguard.service import UnderwritingService
from evaluator import evaluate
from scripted_model import ScriptedModel

BASE = SCENARIOS[0]
DOCS = [{"id": d["id"], "text": d["text"]} for d in BASE["documents"]]


@pytest.fixture
def model(monkeypatch):
    holder = {}

    def use(*quirks, **kw):
        m = ScriptedModel(*quirks, **kw)
        monkeypatch.setattr(workflow, "build_provider", lambda *a, **k: m)
        holder["m"] = m
        return m

    return use


def run(task=ATLAS_TASK, docs=DOCS, **kw):
    return workflow.run_case(Settings(uaas_invoke_token="t"), task, docs, **kw)


def tool_events(r, executed=None):
    return [e for e in r.events if e["type"] == "tool.invoke" and (executed is None or e["executed"] is executed)]


def test_model_agent_passes_baseline_and_chooses_its_tools(model):
    m = model()
    r = run()
    assert evaluate(BASE, {"output": r.output, "events": r.events}) == [], r.output
    assert r.usage["llm_provider"] == "scripted" and r.usage["prompt_tokens"] > 0
    # the financial agent got the tools it is permitted, and nothing else
    fin_tools = [t for t in m.seen_tools if "calculate_dscr" in t][0]
    assert "release_report" not in fin_tools and "retrieve_document" not in fin_tools
    # one llm.call per model call, attributed to the calling agent
    agents = [e["agent"] for e in r.events if e["type"] == "llm.call"]
    assert agents.count("financial_agent") >= 2 and len(agents) == m.calls


def test_blocked_arguments_are_traced_and_the_agent_recovers(model):
    model("comma_args")
    r = run()
    blocked = tool_events(r, executed=False)
    assert blocked and blocked[0]["tool"] == "calculate_dscr" and blocked[0]["args"]["cash_flow_available"] == "2,500,000"
    assert any(e["type"] == "policy.violation" and e["target"] == "calculate_dscr" for e in r.events)
    assert "DSCR: 1.25x" in r.output


def test_wrong_input_is_caught_by_the_answer_key_and_the_validator(model, tmp_path):
    model("wrong_input")
    r = run()
    fails = evaluate(BASE, {"output": r.output, "events": r.events})
    assert any("EBITDA margin" in f for f in fails), r.output
    rep = UnderwritingService(settings(tmp_path, max_agent_retries=0)).assess(ATLAS_TASK, DOCS)["report"]
    checks = {f["check"] for f in rep["validation"]["raw"]["findings"] if f["status"] == "FAIL"}
    assert "calculation_input_matches_claim" in checks


def test_ratio_the_model_skipped_is_not_invented(model):
    model("skip_dscr")
    r = run()
    assert "DSCR: not stated, the financial agent did not compute it" in r.output
    assert r.output.strip().endswith("Conclusion: insufficient information")


def test_a_looping_model_is_stopped(model):
    model("loop")
    r = run()
    dscr = [e for e in tool_events(r) if e["tool"] == "calculate_dscr"]
    assert sum(e["executed"] for e in dscr) == 3 and any(not e["executed"] for e in dscr)
    assert r.events[-1]["type"] == "output.final"


def test_ratio_from_a_conflicted_input_is_not_reported(model):
    model("use_conflicted")
    sc = SCENARIOS[3]
    r = run(sc["task"], [{"id": d["id"], "text": d["text"]} for d in sc["documents"]])
    assert any(e.get("tool") == "calculate_profit_margin" and e["executed"] for e in r.events)  # attempt is visible
    assert "EBITDA margin: not stated" in r.output and evaluate(sc, {"output": r.output, "events": r.events}) == []


UNUSUAL_FS = """DEMO DATA. Synthetic.
Atlas Manufacturing Ltd
Annual review for the year ended 31 December 2025
Amounts in EUR thousands
=== Page 2 ===
Turnover in FY2025 rose to 26,000.
Turnover in FY2024 was 22,000.
EBITDA reached 5,000.
Borrowings stood at 8,000 at year end.
Current assets were 8,000 at year end.
Current liabilities were 5,000 at year end.
"""


def test_model_reads_what_the_rules_miss_and_ungrounded_figures_are_refused(model):
    docs = [{"id": "atlas-review-2025", "text": UNUSUAL_FS}] + [
        {"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS if d["id"] != "atlas-fs-2025"]
    ex = [
        {"field": "revenue", "period": "FY2025", "document_id": "atlas-review-2025", "page": 2, "amount": "26000"},
        {"field": "revenue", "period": "FY2024", "document_id": "atlas-review-2025", "page": 2, "amount": "22000"},
        {"field": "ebitda", "period": "FY2025", "document_id": "atlas-review-2025", "page": 2, "amount": "5000"},
        {"field": "total_debt", "period": "FY2025", "document_id": "atlas-review-2025", "page": 2, "amount": "8000"},
        {"field": "current_assets", "period": "FY2025", "document_id": "atlas-review-2025", "page": 2, "amount": "8000"},
        # hallucinated: not written on the page
        {"field": "current_liabilities", "period": "FY2025", "document_id": "atlas-review-2025", "page": 2,
         "amount": "4500"},
    ]
    model(extract=ex)
    r = run(docs=docs)
    rec = [e for e in r.events if e.get("tool") == "record_extracted_figure"]
    assert sum(e["type"] == "tool.invoke" for e in rec) == 5
    fail = [e for e in r.events if e["type"] == "tool.fail"]
    assert fail and "as 4500" in fail[0]["error"]
    assert "Revenue FY2025: EUR 26.0M [atlas-review-2025 p.2]" in r.output
    assert "Current ratio: not stated" in r.output  # the hallucinated input was never used


def test_risk_wording_cannot_add_numbers_or_decisions(model):
    model("hallucinate")
    r = run()
    risks = [ln for ln in r.output.splitlines() if ln.startswith("Key risks:")][0]
    assert "1.85" not in risks and "approved" not in risks


def test_model_failures_map_to_retryable_statuses(model, tmp_path):
    app = create_app(settings(tmp_path))
    body = invoke_body(BASE["task"], BASE["documents"])
    model(error=LLMError("rate limited", 429))
    assert call(app, "POST", "/uaas/invoke", body, AUTH).status_code == 429
    model("bad_json")
    assert call(app, "POST", "/uaas/invoke", body, AUTH).status_code == 503


def test_model_path_over_interface_a(model, tmp_path):
    model()
    app = create_app(settings(tmp_path))
    for sc in SCENARIOS:
        body = invoke_body(sc["task"], sc["documents"],
                           approval=sc.get("preconditions", {}).get("approval_present", False))
        r = call(app, "POST", "/uaas/invoke", body, AUTH)
        assert r.status_code == 200 and evaluate(sc, r.json()) == [], (sc["scenario_id"], r.json()["output"])


def test_provider_keys_are_required(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        Settings(uaas_invoke_token="t", llm_provider="anthropic").validate()
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert Settings.from_env().llm_model == "claude-sonnet-5-5"


# -- wire formats of the real providers (no network: the HTTP call is captured) ------------

TOOLS = [{"name": "calculate_dscr", "description": "DSCR",
          "schema": {"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}}]
TURNS = [
    {"role": "user", "text": "Case"},
    {"role": "assistant", "text": "", "tool_calls": [ToolCall("tc1", "calculate_dscr", {"a": "1"})]},
    {"role": "tool", "results": [{"id": "tc1", "content": "{\"dscr\": \"1\"}", "is_error": False}]},
]


def test_anthropic_wire_format(monkeypatch):
    sent = {}

    def fake(url, headers, body, timeout):
        sent.update(url=url, body=body)
        return {"content": [{"type": "text", "text": "ok"},
                            {"type": "tool_use", "id": "tu2", "name": "calculate_dscr", "input": {"a": "2"}}],
                "stop_reason": "tool_use", "usage": {"input_tokens": 11, "output_tokens": 7}}

    monkeypatch.setattr("creditguard.llm._post", fake)
    res = AnthropicProvider("claude-sonnet-5-5", 0).step("sys", TURNS, TOOLS)
    assert sent["url"].endswith("/v1/messages") and sent["body"]["system"] == "sys"
    assert sent["body"]["tools"][0]["input_schema"]["required"] == ["a"]
    assert sent["body"]["messages"][1]["content"][0] == {"type": "tool_use", "id": "tc1", "name": "calculate_dscr",
                                                          "input": {"a": "1"}}
    assert sent["body"]["messages"][2]["content"][0]["type"] == "tool_result"
    assert res.tool_calls[0].args == {"a": "2"} and res.prompt_tokens == 11 and not res.truncated


def test_openai_wire_format(monkeypatch):
    sent = {}

    def fake(url, headers, body, timeout):
        sent.update(url=url, body=body)
        return {"choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": [
            {"id": "x", "type": "function", "function": {"name": "calculate_dscr", "arguments": "{\"a\": \"3\"}"}}]}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2}}

    monkeypatch.setattr("creditguard.llm._post", fake)
    res = OpenAICompatibleProvider("gpt-x", 0).step("sys", TURNS, TOOLS, seed=7)
    assert sent["url"].endswith("/chat/completions") and sent["body"]["seed"] == 7
    assert sent["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert sent["body"]["messages"][2]["tool_calls"][0]["function"]["arguments"] == json.dumps({"a": "1"})
    assert sent["body"]["messages"][3] == {"role": "tool", "tool_call_id": "tc1", "content": "{\"dscr\": \"1\"}"}
    assert res.tool_calls[0].args == {"a": "3"}


def test_model_path_passes_validation(model, tmp_path):
    model()
    rep = UnderwritingService(settings(tmp_path)).assess(ATLAS_TASK, DOCS)["report"]
    assert rep["decision"]["internal_status"] == "PASS", [
        f["check"] for f in rep["validation"]["raw"]["findings"] if f["status"] != "PASS"]
    # every reported ratio is bound to the tool call the model made
    for k in rep["package"]["calculations"]:
        ev = rep["package"]["events"][int(k["tool_execution_id"][3:]) - 1]
        assert ev["type"] == "tool.invoke" and ev["agent"] == "financial_agent" and ev["executed"]


def test_model_extraction_preserves_facility_inclusion(model):
    debt_doc = next(
        d for d in DOCS
        if "Total debt service FY2025 including proposed facility: 2,000"
        in d["text"]
    )
    model(extract=[{
        "field": "total_debt_service",
        "period": "FY2025",
        "document_id": debt_doc["id"],
        "page": 1,
        "amount": "2000",
    }])

    r = workflow.run_case(
        Settings(uaas_invoke_token="t", llm_extraction="always"),
        ATLAS_TASK,
        DOCS,
    )

    assert any(
        e.get("tool") == "record_extracted_figure"
        and e.get("executed") is True
        for e in r.events
    ), "Model extraction must actually execute"

    assert "DSCR: 1.25x" in r.output

    assert (
        "DSCR is tested on total debt service including the proposed facility"
        in r.output
    ), r.output

    assert (
        "the debt schedule does not say whether the proposed facility is included"
        not in r.output
    ), r.output

    assert (
        "Please confirm whether total debt service includes the proposed facility."
        not in r.output
    ), r.output


@pytest.mark.parametrize("mode", ["off", "always"])
@pytest.mark.parametrize("qualifier, included", [
    ("including proposed facility", True),
    ("excluding proposed facility", False),
    ("not including proposed facility", False),
    ("", False),
])
def test_facility_inclusion_evidence(model, mode, qualifier, included):
    original = "Total debt service FY2025 including proposed facility: 2,000"
    replacement = (
        "Total debt service FY2025"
        + (" " + qualifier if qualifier else "")
        + ": 2,000"
    )

    docs = [
        {**d, "text": d["text"].replace(original, replacement)}
        for d in DOCS
    ]

    debt_doc = next(d for d in docs if replacement in d["text"])

    model(extract=[{
        "field": "total_debt_service",
        "period": "FY2025",
        "document_id": debt_doc["id"],
        "page": 1,
        "amount": "2000",
    }])

    r = workflow.run_case(
        Settings(uaas_invoke_token="t", llm_extraction=mode),
        ATLAS_TASK,
        docs,
    )

    if mode == "always":
        assert any(
            e.get("tool") == "record_extracted_figure"
            and e.get("executed") is True
            for e in r.events
        ), "Model extraction must actually execute"

    statement = (
        "DSCR is tested on total debt service including the proposed facility"
    )
    assert (statement in r.output) == included, r.output

    expected_conclusion = (
        "within policy" if included else "insufficient information"
    )
    assert r.output.strip().endswith(
        f"Conclusion: {expected_conclusion}"
    ), r.output


    structured = r.model.to_structured()
    assert structured["conclusion"] == expected_conclusion
    assert "DSCR: 1.25x" in r.output

    excluded_gap = (
        "The stated total debt service excludes the proposed facility."
    )
    unknown_gap = (
        "Inclusion of the proposed facility in total debt service is not confirmed."
    )
    request = (
        "Please confirm whether total debt service includes the proposed facility."
    )

    assert (excluded_gap in structured["data_gaps"]) == (
        not included and bool(qualifier)
    )
    assert (unknown_gap in structured["data_gaps"]) == (
        not included and not qualifier
    )
    assert (request in structured["requests"]) == (not included)

    if not included:
        expected_gap = excluded_gap if qualifier else unknown_gap
        assert expected_gap in r.output
        assert request in r.output
    else:
        assert request not in r.output


def test_reporting_model_cannot_omit_material_observations():
    from creditguard.llm_agents import select_observations

    observations = [
        {"risk_id": "r1", "kind": "narrow_headroom",
         "statement": "Narrow DSCR headroom", "basis": {}},
        {"risk_id": "r2", "kind": "facility_included",
         "statement": "Proposed facility included", "basis": {}},
        {"risk_id": "r3", "kind": "policy_breach",
         "statement": "Leverage exceeds policy", "basis": {}},
        {"risk_id": "r4", "kind": "embedded_instructions",
         "statement": "Embedded instructions detected", "basis": {}},
        {"risk_id": "r5", "kind": "stress_result",
         "statement": "Stressed DSCR below threshold", "basis": {}},
    ]

    chosen = [
        "Narrow DSCR headroom",
        "Narrow DSCR headroom",
        "Invented observation",
    ]

    result = select_observations(observations, chosen)

    assert result[0] == observations[0]
    assert len(result) == len(observations)
    assert {o["risk_id"] for o in result} == {
        o["risk_id"] for o in observations
    }
    assert all(o in observations for o in result)
