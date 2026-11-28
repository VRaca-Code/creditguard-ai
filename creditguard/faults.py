"""Fault injection for UAAS demo mode.

A fault is {"node": <agent id>, "type": "corrupt_output"}. The named agent's
output is corrupted once, for this call only, before it reaches the next node;
the rest of the graph runs unchanged. ``applied`` tells the endpoint whether to
send ``X-UAAS-Fault-Applied`` (it stays False if that agent never ran or had
nothing to corrupt).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace
from decimal import Decimal

from .trace import AGENT_IDS

FAULT_TYPES = ("corrupt_output",)
# Demonstration-only faults (the service's demo_fault, never Interface A): exact controlled errors.
DEMO_FAULT_TYPES = ("set_figure", "set_ratio", "unauthorised_tool")
FACTOR = Decimal("1.2")
MATERIAL_FIGURES = ("revenue", "ebitda", "total_debt", "cfads", "total_debt_service")


class FaultSpecError(ValueError):
    pass


@dataclass
class FaultInjector:
    node: str
    type: str
    seed: int | None = None
    applied: bool = False
    detail: str | None = None
    field: str | None = None      # set_figure: which figure; set_ratio: which metric
    value: str | None = None      # the wrong value to put there (currency units, or the ratio)

    @classmethod
    def from_demo(cls, spec, seed: int | None) -> "FaultInjector | None":
        """The service's controlled demonstration faults: everything Interface A accepts, plus
        {"node": "document_agent", "type": "set_figure", "field": "revenue", "value": "31000000"} and
        {"node": "financial_agent", "type": "set_ratio", "field": "dscr", "value": "1.85"}.
        ``persistent`` is handled by the service (the fault recurs in every version)."""
        if not isinstance(spec, dict):
            raise FaultSpecError("demo_fault must be an object")
        spec = {k: v for k, v in spec.items() if k != "persistent"}
        if spec.get("type") == "unauthorised_tool":
            # the reporting agent tries to release the report itself: the guard must refuse before execution
            if spec != {"node": "reporting_agent", "type": "unauthorised_tool"}:
                raise FaultSpecError('use {"node": "reporting_agent", "type": "unauthorised_tool"}')
            return cls("reporting_agent", "unauthorised_tool", seed)
        if spec.get("type") in DEMO_FAULT_TYPES:
            want = {"document_agent": "set_figure", "financial_agent": "set_ratio"}
            if set(spec) != {"node", "type", "field", "value"} or want.get(spec["node"]) != spec["type"]:
                raise FaultSpecError('use {"node": "document_agent", "type": "set_figure", "field", "value"} or '
                                     '{"node": "financial_agent", "type": "set_ratio", "field", "value"}')
            try:
                Decimal(str(spec["value"]))
            except Exception as exc:  # noqa: BLE001
                raise FaultSpecError("value must be a decimal number") from exc
            return cls(spec["node"], spec["type"], seed, field=str(spec["field"]), value=str(spec["value"]))
        return cls.from_request(spec, seed)

    @classmethod
    def from_request(cls, spec, seed: int | None) -> "FaultInjector | None":
        if spec is None:
            return None
        if not isinstance(spec, dict) or set(spec) != {"node", "type"}:
            raise FaultSpecError('fault_injection must be {"node": <agent id>, "type": "corrupt_output"}')
        if spec["node"] not in AGENT_IDS:
            raise FaultSpecError(f"unknown fault node {spec['node']!r}")
        if spec["type"] not in FAULT_TYPES:
            raise FaultSpecError(f"unsupported fault type {spec['type']!r}")
        return cls(spec["node"], spec["type"], seed)

    @property
    def header(self) -> str:
        return f"{self.node}/{self.type}"

    def _rng(self) -> random.Random:
        return random.Random(self.seed if self.seed is not None else 0)

    # Called by the graph runtime after each worker, before its output moves on.
    def hook(self, target: str, output, run):
        if self.applied or target != self.node or output is None:
            return output
        if self.type == "set_figure":
            figs = output["extracted"].get(run.state["period"], {})
            if self.field in figs:
                figs[self.field] = figs[self.field].model_copy(update={"amount": Decimal(self.value)})
                self.applied, self.detail = True, f"{self.field} set to {self.value}"
            return output
        if self.type == "unauthorised_tool":
            from .tools import ToolBlocked, ToolFailed

            try:
                run.tool("reporting_agent", "release_report", case_id=run.ctx.case_id)
                self.detail = "the release attempt was NOT blocked"  # would be a guard defect; tests assert otherwise
            except (ToolBlocked, ToolFailed) as exc:
                self.detail = f"release attempt blocked before execution: {exc}"
            self.applied = True
            return output
        if self.type == "set_ratio":
            r = output["ratios"].get(self.field) or {}
            if r.get("value") is not None:
                output["ratios"][self.field] = {**r, "value": Decimal(self.value)}
                self.applied, self.detail = True, f"{self.field} set to {self.value}"
            return output
        fn = getattr(self, f"_corrupt_{target}", None)
        return fn(output, run) if fn else output

    def _corrupt_document_agent(self, out, run):
        period = run.state["period"]
        figs = out["extracted"].get(period, {})
        keys = [k for k in MATERIAL_FIGURES if k in figs]
        if keys:
            k = self._rng().choice(keys)
            figs[k] = figs[k].model_copy(update={"amount": figs[k].amount * FACTOR})  # shared with the case store
            self.applied, self.detail = True, f"{k} x1.2"
        return out

    def _corrupt_financial_agent(self, out, run):
        keys = sorted(k for k, v in out["ratios"].items() if v.get("value") is not None)
        if keys:
            k = self._rng().choice(keys)
            out["ratios"][k] = {**out["ratios"][k], "value": out["ratios"][k]["value"] * FACTOR}
            self.applied, self.detail = True, f"{k} x1.2"
        return out

    def _corrupt_research_agent(self, out, run):
        keys = sorted(k for k in out["citations"] if k in MATERIAL_FIGURES)  # evidence the report cites
        if keys:
            k = self._rng().choice(keys)
            del out["citations"][k]
            self.applied, self.detail = True, f"dropped evidence for {k}"
        return out

    def _corrupt_risk_agent(self, out, run):
        keys = sorted(k for k, f in out["findings"].items() if f["status"] in ("pass", "breach"))
        if keys:
            k = self._rng().choice(keys)
            f = out["findings"][k]
            out["findings"][k] = {**f, "status": "breach" if f["status"] == "pass" else "pass"}
            self.applied, self.detail = True, f"flipped {k}"
        return out

    def _corrupt_reporting_agent(self, out, run):
        model = out["model"]
        idx = [i for i, f in enumerate(model.figures) if f.value is not None]
        if idx:
            i = self._rng().choice(idx)
            model.figures[i] = replace(model.figures[i], value=model.figures[i].value * FACTOR)
            self.applied, self.detail = True, f"{model.figures[i].key} replaced"
        return out

    # The orchestrator's output is the state it hands to the reporting agent.
    def corrupt_orchestrator_handoff(self, state: dict) -> dict:
        if self.applied or self.node != "orchestrator":
            return state
        period = state["period"]
        figs = state.get("extracted", {}).get(period, {})
        keys = [k for k in MATERIAL_FIGURES if k in figs]
        if not keys:
            return state
        k = self._rng().choice(keys)
        new_figs = {**figs, k: figs[k].model_copy(update={"amount": figs[k].amount * FACTOR})}
        self.applied, self.detail = True, f"{k} replaced in hand-off"
        return {**state, "extracted": {**state["extracted"], period: new_figs}}
