"""Execution evidence export (standalone completion).

A complete, machine-readable record of what CreditGuard did for one report version: the model and prompt version,
the agent topology and the delegation sequence that actually ran, every agent's outputs, claims with their source
references and excerpts, calculations, every tool execution record (timestamps, duration, errors, retries), the
policy context, the structured report, every error, the retry history and the timing.

This is **evidence for a later independent evaluation**, not a validation result. It never contains a validator
verdict that did not happen, and it never removes or rewrites an error: errors are collected from the stored
records exactly as they were written. See docs/EXECUTION_EVIDENCE_CONTRACT.md.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from .validation.package import payload_sha256

EVIDENCE_SCHEMA = "creditguard.execution-evidence/1.0"
NOTICE = ("Execution evidence export. This is not a validation report and contains no independent validation "
          "result. It records what CreditGuard executed so that an independent validator can evaluate it later.")
AGENT_ORDER = ("orchestrator", "document_agent", "research_agent", "financial_agent", "risk_agent",
               "reporting_agent")


def independent_validation_status(r: dict) -> dict:
    """What can truthfully be said about independent validation of this version."""
    v, dec = r.get("validation") or {}, r.get("decision") or {}
    mode = v.get("mode")
    raw = v.get("raw") if isinstance(v.get("raw"), dict) else {}
    validator = raw.get("validator") if isinstance(raw.get("validator"), dict) else {}
    if mode == "real" and v.get("available") and validator.get("mode") == "real" and r.get("verification_valid"):
        return {"status": "PERFORMED", "mode": "real", "validator": validator,
                "validation_id": raw.get("validation_id"), "uaas_status": dec.get("uaas_status"),
                "statement": f"Independently validated by UAAS {validator.get('version')}."}
    if mode == "mock":
        return {"status": "NOT_PERFORMED", "mode": "mock",
                "statement": "Independent validation: Not performed. An internal development mock was run; its "
                             "output is a regression check, not independent validation."}
    if mode == "real":
        return {"status": "NOT_PERFORMED", "mode": "real",
                "statement": "Independent validation: Not performed. The UAAS call did not produce a usable, "
                             "bound result.", "error": v.get("error")}
    return {"status": "NOT_PERFORMED", "mode": mode or "not_performed",
            "statement": "Independent validation: Not performed."}


def _iso(ts) -> str | None:
    if not isinstance(ts, (int, float)):
        return None
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _agent_outputs(pkg: dict) -> dict:
    """Each agent's outputs, read from the trusted records (never re-derived or summarised by a model)."""
    tools = pkg.get("tool_executions") or []
    structured = (pkg.get("report") or {}).get("structured") or {}
    by_agent = {a: {"tool_execution_ids": [t["execution_id"] for t in tools if t.get("calling_agent") == a],
                    "messages_to_orchestrator": sum(1 for e in pkg.get("events") or []
                                                    if e.get("type") == "agent.message" and e.get("agent") == a)}
                for a in AGENT_ORDER}
    by_agent["document_agent"]["claims"] = [c.get("claim_id") for c in pkg.get("claims") or []]
    by_agent["research_agent"]["retrievals"] = [e.get("result") for e in pkg.get("events") or []
                                                if e.get("type") == "retrieval.query"]
    by_agent["financial_agent"]["calculations"] = [k.get("calc_id") for k in pkg.get("calculations") or []]
    by_agent["risk_agent"]["key_risks"] = structured.get("key_risks")
    by_agent["risk_agent"]["policy_observations"] = structured.get("policy")
    by_agent["reporting_agent"]["conclusion"] = structured.get("conclusion")
    by_agent["reporting_agent"]["data_gaps"] = structured.get("data_gaps")
    by_agent["orchestrator"]["delegations"] = [e.get("target") for e in pkg.get("events") or []
                                               if e.get("type") == "agent.delegate"]
    return by_agent


def collect_errors(r: dict) -> list[dict]:
    """Every error in the stored record, unfiltered and unaltered."""
    pkg = r.get("package") or {}
    errors = []
    for t in pkg.get("tool_executions") or []:
        if t.get("status") != "succeeded" or t.get("error"):
            errors.append({"source": "tool_execution", "execution_id": t.get("execution_id"),
                           "agent": t.get("calling_agent"), "tool_id": t.get("tool_id"), "status": t.get("status"),
                           "error": t.get("error")})
    for e in pkg.get("events") or []:
        if e.get("error") or e.get("type") in ("tool.fail", "policy.violation", "agent.error"):
            errors.append({"source": "trace_event", "type": e.get("type"), "agent": e.get("agent"),
                           "target": e.get("target") or e.get("tool"), "error": e.get("error")})
    v = r.get("validation") or {}
    if v.get("mode") not in (None, "not_performed") and v.get("error"):
        errors.append({"source": "validation_call", "mode": v.get("mode"), "error": v.get("error")})
    dec = r.get("decision") or {}
    if dec.get("internal_status") in ("FAIL", "INCONCLUSIVE", "UNAVAILABLE"):
        errors.append({"source": "enforcement", "internal_status": dec.get("internal_status"),
                       "action": dec.get("action"), "reasons": dec.get("reasons")})
    return errors


def build_evidence(r: dict, versions: list[dict], *, generated_by: str | None = None) -> dict:
    """The execution evidence for report ``r``; ``versions`` are all versions of the same run (retry history)."""
    from .orchestration.topology import topology

    pkg = r.get("package") or {}
    usage = r.get("usage") or {}
    tools = pkg.get("tool_executions") or []
    orchestrator = usage.get("orchestrator")
    body = {
        "evidence_schema": EVIDENCE_SCHEMA,
        "document_type": "EXECUTION_EVIDENCE",
        "is_validation_report": False,
        "notice": NOTICE,
        "independent_validation": independent_validation_status(r),
        "generated_at": _iso(time.time()),
        "generated_by": generated_by,
        "synthetic_demo_data": True,
        "case_id": r.get("case_id"), "run_id": r.get("run_id"), "report_id": r.get("report_id"),
        "version": r.get("version"), "state": r.get("state"),
        "thread_id": usage.get("thread_id"),
        "thread_id_note": None if usage.get("thread_id") else
        f"no LangGraph thread: this version was executed by the {orchestrator or 'unknown'} orchestrator",
        "model": {
            "provider": usage.get("llm_provider"), "model_id": usage.get("llm_model"),
            "execution_mode": usage.get("execution_mode"),
            "live_llm_execution": usage.get("execution_mode") == "live",
            "prompt_version": usage.get("prompt_version"), "llm_calls": usage.get("llm_calls"),
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "seed": usage.get("seed"),
        },
        "agent_topology": {
            "executed_by_orchestrator": orchestrator,
            "observed_delegation_sequence": [e.get("target") for e in pkg.get("events") or []
                                             if e.get("type") == "agent.delegate"],
            "declared_langgraph_topology": topology(),
        },
        "agent_outputs": _agent_outputs(pkg),
        "claims": pkg.get("claims") or [],
        "source_documents": [{k: d.get(k) for k in ("document_id", "sha256", "period", "unit_header", "currency")}
                             | {"page_count": len(d.get("pages") or [])} for d in pkg.get("documents") or []],
        "calculations": pkg.get("calculations") or [],
        "tool_executions": tools,
        "policy_context": pkg.get("policy"),
        "structured_report": (pkg.get("report") or {}).get("structured"),
        "report_text": r.get("text"),
        "trace_events": pkg.get("events") or [],
        "errors": collect_errors(r),
        "retry_history": {
            "report_versions": [{"report_id": x.get("report_id"), "version": x.get("version"),
                                 "state": x.get("state"), "action": (x.get("decision") or {}).get("action"),
                                 "remediation_targets": sorted(((x.get("remediation") or {}).get("context") or {})
                                                               .get("targets") or [])}
                                for x in versions],
            "tool_retries": [{"execution_id": t["execution_id"], "attempt": t.get("attempt"),
                              "retry_of": t.get("retry_of")} for t in tools if (t.get("attempt") or 1) > 1],
            "registry_retries_tools": False,
        },
        "timing": {
            "run_started_at": usage.get("started_at"), "run_completed_at": usage.get("completed_at"),
            "run_duration_ms": usage.get("duration_ms"),
            "tool_time_ms": round(sum(t.get("duration_ms") or 0 for t in tools), 3),
            "validation_call": usage.get("validation_call"),
            "state_history": [{**h, "at_iso": _iso(h.get("at"))} for h in r.get("state_history") or []],
        },
        "human_review": {"commentary": r.get("commentary") or [], "standalone_review": r.get("standalone_review"),
                         "verified_release_review": r.get("review")},
        "integrity": {"package_sha256": payload_sha256(pkg) if pkg else None,
                      "request_sha256": r.get("request_sha256")},
    }
    body["integrity"]["evidence_sha256"] = payload_sha256({k: v for k, v in body.items() if k != "integrity"})
    return body
