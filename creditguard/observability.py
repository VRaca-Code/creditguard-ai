"""Observability: one set of correlation identifiers for logs, OpenTelemetry spans and LangSmith runs.

Identifiers: case_id, run_id, thread_id, report_version, report_id, tool_execution_id, correlation_id. They are
set for the duration of a run (``correlate``) and attached to:

* every LangChain model call (``run_config``): run name, tags and metadata, so a LangSmith trace can be found from
  a report, and a report from a trace
* structured access logs and OpenTelemetry span attributes (``current``)

LangSmith is enabled only by its own environment variables (LANGSMITH_TRACING=true and LANGSMITH_API_KEY). It is
an observability tool. It is not a validator, its traces are not validation evidence, and nothing here sends data
to UAAS. Values are redacted before they leave the process.
"""
from __future__ import annotations

import contextvars
import os
import re
from contextlib import contextmanager

_CORRELATION: contextvars.ContextVar[dict] = contextvars.ContextVar("creditguard_correlation", default={})
KEYS = ("case_id", "run_id", "thread_id", "report_version", "report_id", "tool_execution_id", "correlation_id",
        "organisation_id", "stage")
_SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|sk-ant-[A-Za-z0-9_-]{8,}|lsv2_[A-Za-z0-9_]{8,}|"
                     r"(?i:bearer)\s+[A-Za-z0-9._~+/=-]{8,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+)")
_SENSITIVE_KEYS = re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization|cookie)")


def redact(value):
    """Replace credentials (API keys, bearer tokens, JWTs, secret-named fields) with ``[REDACTED]``."""
    if isinstance(value, str):
        return _SECRET.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {k: "[REDACTED]" if _SENSITIVE_KEYS.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


@contextmanager
def correlate(**ids):
    """Set correlation identifiers for the enclosed code (nested calls add to the outer ones)."""
    merged = {**_CORRELATION.get(), **{k: v for k, v in ids.items() if v is not None and k in KEYS}}
    token = _CORRELATION.set(merged)
    try:
        yield merged
    finally:
        _CORRELATION.reset(token)


def current() -> dict:
    return dict(_CORRELATION.get())


def run_config(name: str, **extra) -> dict:
    """LangChain ``RunnableConfig`` for one model call: visible in LangSmith when tracing is enabled."""
    ids = {**current(), **{k: v for k, v in extra.items() if v is not None}}
    tags = ["creditguard", "observability-not-validation"] + [f"{k}:{ids[k]}" for k in ("case_id", "thread_id")
                                                               if ids.get(k)]
    return {"run_name": f"creditguard.{name}", "tags": tags, "metadata": redact(ids)}


def langsmith_status() -> dict:
    """Whether LangSmith tracing is configured. Never returns the key."""
    tracing = os.environ.get("LANGSMITH_TRACING", os.environ.get("LANGCHAIN_TRACING_V2", "")).lower() == "true"
    key = bool(os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY"))
    return {"enabled": tracing and key, "tracing_flag": tracing, "api_key_configured": key,
            "project": os.environ.get("LANGSMITH_PROJECT") or os.environ.get("LANGCHAIN_PROJECT") or "default",
            "role": "observability only; not a validator; traces are not validation evidence"}


def span_attributes() -> dict:
    return {f"creditguard.{k}": str(v) for k, v in current().items()}
