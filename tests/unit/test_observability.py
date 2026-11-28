"""Correlation identifiers, redaction and LangSmith configuration (observability, never validation)."""
import ast
from pathlib import Path

from creditguard.observability import correlate, current, langsmith_status, redact, run_config, span_attributes

ROOT = Path(__file__).resolve().parents[2]


def test_correlation_ids_nest_and_reach_model_call_config():
    with correlate(case_id="CASE-ATLAS-01", run_id="RUN-1"):
        with correlate(thread_id="t-9", report_version=2, stage="risk_agent"):
            cfg = run_config("assess_risk")
            assert cfg["metadata"] == {"case_id": "CASE-ATLAS-01", "run_id": "RUN-1", "thread_id": "t-9",
                                       "report_version": 2, "stage": "risk_agent"}
            assert "observability-not-validation" in cfg["tags"] and "case_id:CASE-ATLAS-01" in cfg["tags"]
            assert span_attributes()["creditguard.thread_id"] == "t-9"
        assert "thread_id" not in current()
    assert current() == {}


def test_redaction_removes_credentials():
    blob = {"api_key": "x", "note": "key sk-ant-abcdefgh12345 and Bearer eyJhbGciOi.eyJzdWIiOi.sig-part",
            "nested": [{"Authorization": "Bearer abcdefghijkl"}], "dscr": "1.25"}
    out = redact(blob)
    assert out["api_key"] == "[REDACTED]" and out["nested"][0]["Authorization"] == "[REDACTED]"
    assert "sk-ant" not in out["note"] and "eyJ" not in out["note"] and out["dscr"] == "1.25"


def test_langsmith_status_never_exposes_the_key(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_pt_secretsecret")
    st = langsmith_status()
    assert st["enabled"] and "secret" not in repr(st) and "not a validator" in st["role"]
    monkeypatch.delenv("LANGSMITH_API_KEY")
    assert not langsmith_status()["enabled"]


def test_every_langchain_model_invocation_carries_the_run_config():
    tree = ast.parse((ROOT / "creditguard/lc_models.py").read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "invoke"]
    assert calls and all(any(k.arg == "config" for k in c.keywords) for c in calls)
