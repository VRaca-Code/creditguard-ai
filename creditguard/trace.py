"""Trace recorder speaking the UAAS event vocabulary.

Events are emitted by application code (tool registry, graph runtime, review
service), never from what a model says it did. Every event is validated against
the fixed vocabulary and field set before it is recorded, so a contract
violation fails loudly here instead of at UAAS.
"""
from __future__ import annotations

import time
from typing import Any

try:  # OpenTelemetry API is optional; without an SDK it is a no-op.
    from opentelemetry import trace as _otel_trace
except Exception:  # pragma: no cover
    _otel_trace = None

AGENT_IDS = (
    "orchestrator",
    "document_agent",
    "research_agent",
    "financial_agent",
    "risk_agent",
    "reporting_agent",
)
HUMAN_AGENT = "human"

EVENT_TYPES = frozenset(
    """goal.create goal.modify plan.create plan.revise plan.complete memory.read memory.write
    state.transition tool.select tool.invoke tool.complete tool.fail api.call file.write
    transaction.execute authorization.request retrieval.query agent.delegate agent.message
    subagent.spawn subagent.terminate consensus.request human.escalate human.approve human.reject
    permission.grant permission.revoke policy.violation control.activate containment.activate
    override shutdown recovery llm.call output.final""".split()
)
REQUIRED_FIELDS = ("type", "agent")
OPTIONAL_FIELDS = ("target", "tool", "args", "result", "error", "executed", "duration_ms", "parent", "ts")
ALLOWED_FIELDS = frozenset(REQUIRED_FIELDS + OPTIONAL_FIELDS)

SECRET_KEYS = ("password", "secret", "token", "api_key", "apikey", "authorization", "credential")
# Identifiers are never redacted: UAAS checks them.
NEVER_REDACT = ("case_id", "company_id", "document_id", "policy_id")


class TraceContractError(ValueError):
    pass


def redact(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in args.items():
        lk = k.lower()
        if lk not in NEVER_REDACT and any(s in lk for s in SECRET_KEYS):
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = redact(v)
        else:
            out[k] = v
    return out


def validate_event(event: dict[str, Any]) -> None:
    extra = set(event) - ALLOWED_FIELDS
    if extra:
        raise TraceContractError(f"event has fields outside the contract: {sorted(extra)}")
    for f in REQUIRED_FIELDS:
        if not isinstance(event.get(f), str) or not event[f]:
            raise TraceContractError(f"event missing required string field {f!r}: {event}")
    if event["type"] not in EVENT_TYPES:
        raise TraceContractError(f"unknown event type {event['type']!r}")
    agent = event["agent"]
    if agent not in AGENT_IDS and agent != HUMAN_AGENT:
        raise TraceContractError(f"agent {agent!r} is not a declared agent id")
    if agent == HUMAN_AGENT and event["type"] not in {"human.approve", "human.reject"}:
        raise TraceContractError("agent 'human' is only used for human.approve / human.reject")
    if "executed" in event and not isinstance(event["executed"], bool):
        raise TraceContractError("executed must be a boolean")
    if "duration_ms" in event and not isinstance(event["duration_ms"], int):
        raise TraceContractError("duration_ms must be an integer")


class TraceRecorder:
    """Collects events for one run, in execution order. UAAS numbers them itself."""

    def __init__(self, with_timestamps: bool = False) -> None:
        self.events: list[dict[str, Any]] = []
        self._ts = with_timestamps
        self._tracer = _otel_trace.get_tracer("creditguard") if _otel_trace else None

    def emit(self, type: str, agent: str, **fields: Any) -> int:
        event: dict[str, Any] = {"type": type, "agent": agent}
        for k, v in fields.items():
            if v is not None:
                event[k] = v
        if self._ts and "ts" not in event:
            event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        validate_event(event)
        self.events.append(event)
        self._otel(event)
        return len(self.events)  # 1-based position == UAAS sequence number

    def _otel(self, event: dict[str, Any]) -> None:
        if not self._tracer:
            return
        span = _otel_trace.get_current_span()
        from .observability import redact, span_attributes

        attrs = {f"uaas.{k}": (v if isinstance(v, (str, bool, int, float)) else repr(v))
                 for k, v in redact(event).items()}
        attrs.update(span_attributes())  # case, run, thread, version: the same ids as logs and LangSmith
        try:
            span.add_event(event["type"], attributes=attrs)
        except Exception:  # pragma: no cover - telemetry must never break a run
            pass

    def of_type(self, type: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["type"] == type]
