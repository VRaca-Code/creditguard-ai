"""A scripted stand-in for a language model, used to test the model path without network access.

It speaks the same interface as the real providers (``step`` with tool use) and plays a well-behaved agent by
default. ``quirks`` make it misbehave the way real models do, so the tests can show what CreditGuard does then:

  comma_args     first DSCR call uses "2,500,000"-style arguments (blocked), then corrects itself
  wrong_input    computes the EBITDA margin against prior-year revenue instead of this year's
  skip_dscr      never calls calculate_dscr
  loop           calls calculate_dscr with the same arguments forever
  use_conflicted computes ratios from a conflicted input anyway
  hallucinate    invents a figure and a lending decision in the risk wording
  bad_json       never returns valid JSON
  extract=[...]  figures to report from the documents (each dict: field, period, document_id, page, amount)
"""
from __future__ import annotations

import json
import re

from creditguard.llm import DeterministicProvider, StepResult, ToolCall

RATIO_CALLS = [
    ("calculate_dscr", {"cash_flow_available": "cfads", "annual_debt_service": "total_debt_service"}),
    ("calculate_debt_to_ebitda", {"total_debt": "total_debt", "ebitda": "ebitda"}),
    ("calculate_current_ratio", {"current_assets": "current_assets", "current_liabilities": "current_liabilities"}),
    ("calculate_profit_margin", {"profit": "ebitda", "revenue": "revenue"}),
    ("calculate_revenue_growth", {"current_revenue": "revenue", "prior_revenue": "prior_revenue"}),
]


class ScriptedModel:
    name = "scripted"
    supports_tools = True

    def __init__(self, *quirks, extract=None, error=None):
        self.quirks = set(quirks)
        self.extract = extract or []
        self.error = error
        self.calls = 0
        self.seen_tools: list[list[str]] = []

    def step(self, system, turns, tools, seed=None, max_tokens=1024):
        self.calls += 1
        if self.error:
            raise self.error
        if "bad_json" in self.quirks:
            return StepResult("Sure! Here is my answer.", [], prompt_tokens=10, completion_tokens=5)
        self.seen_tools.append([t["name"] for t in tools])
        user = turns[0]["text"]
        if "orchestrator" in system:
            msg = user.split("Request:\n", 1)[-1]
            data = DeterministicProvider._classify_request({"message": msg})
            data["out_of_scope_kind"] = "personal_credit" if data["intent"] == "out_of_scope" else None
            return self._json(data)
        if "document agent" in system:
            return self._json({"figures": self.extract, "embedded_instructions": []})
        if "reporting agent" in system:
            cands = json.loads(user)["candidate_risks"]
            risks = list(cands)
            if "hallucinate" in self.quirks:
                risks = ["DSCR is a comfortable 1.85x", "the loan should be approved"] + risks
            return self._json({"risks": risks})
        if "financial agent" in system:
            return self._financial(turns)
        raise AssertionError("unexpected prompt")

    @staticmethod
    def _json(data):
        return StepResult(json.dumps(data), [], prompt_tokens=100, completion_tokens=20)

    def _financial(self, turns):
        brief = json.loads(turns[0]["text"].split("Case:\n", 1)[1])
        results = [r for t in turns if t["role"] == "tool" for r in t["results"]]
        n = len([t for t in turns if t["role"] == "assistant"])
        if n == 0:
            return StepResult("", [
                ToolCall("t1", "retrieve_financial_data", {"case_id": brief["case_id"], "period": brief["period"]}),
                ToolCall("t2", "retrieve_financial_data", {"case_id": brief["case_id"], "period": brief["prior_period"]}),
            ], prompt_tokens=200, completion_tokens=40)
        if "loop" in self.quirks:
            return StepResult("", [ToolCall(f"l{n}", "calculate_dscr", {"cash_flow_available": "1",
                                                                     "annual_debt_service": "1"})])
        cur = json.loads(results[0]["content"])["fields"]
        prior = json.loads(results[1]["content"])["fields"]
        data = dict(cur)
        if "revenue" in prior:
            data["prior_revenue"] = prior["revenue"]
        if n == 1:
            calls = []
            for i, (tool, args) in enumerate(RATIO_CALLS):
                if tool == "calculate_dscr" and "skip_dscr" in self.quirks:
                    continue
                spec = dict(args)
                if tool == "calculate_profit_margin" and "wrong_input" in self.quirks:
                    spec["revenue"] = "prior_revenue"
                if any(f in brief["conflicted_fields"] and "use_conflicted" not in self.quirks for f in spec.values()):
                    continue
                if "use_conflicted" in self.quirks:  # invents a value for an input it was not given
                    for f in spec.values():
                        data.setdefault(f, "26000000")
                if any(f not in data for f in spec.values()):
                    continue
                values = {a: data[f] for a, f in spec.items()}
                if tool == "calculate_dscr" and "comma_args" in self.quirks:
                    values = {a: f"{int(v):,}" for a, v in values.items()}
                calls.append(ToolCall(f"c{i}", tool, values))
            return StepResult("", calls, prompt_tokens=300, completion_tokens=80)
        if n == 2 and "comma_args" in self.quirks:
            blocked = [r for r in results if r["is_error"]]
            if blocked:
                return StepResult("", [ToolCall("fix", "calculate_dscr", {
                    "cash_flow_available": data["cfads"], "annual_debt_service": data["total_debt_service"]})])
        return StepResult("DONE", [], prompt_tokens=300, completion_tokens=2)
