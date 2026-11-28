"""Combined live acceptance suite (final mandate, section 27). Never part of the default run, never mocked.

Requires all of: genuine LangGraph and LangChain installed, a real OpenAI or Anthropic key, a PostgreSQL checkpoint
database, and real UAAS Interface B access. Without them the module is reported as BLOCKED (a skip with the exact
missing items), which is never counted as a pass.

    FULL_STACK=1 LLM_PROVIDER=langchain_anthropic ANTHROPIC_API_KEY=... \\
    CHECKPOINT_DATABASE_URL=postgresql://... \\
    UAAS_VALIDATE_URL=... UAAS_VALIDATE_TOKEN=... UAAS_SUPPORTED_VERSIONS=... \\
    python -m pytest -q -rs tests/live/test_full_stack_uaas.py

Evidence for every scenario is written to docs/evidence/full-stack/.
"""
import asyncio
import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence" / "full-stack"


def _blockers() -> list[str]:
    b = []
    if os.environ.get("FULL_STACK") != "1":
        b.append("FULL_STACK=1 not set")
    from creditguard.orchestration import langgraph_available

    if not langgraph_available() or importlib.util.find_spec("langchain_core") is None:
        b.append("LangGraph/LangChain not installed (pip install -r requirements-langgraph.txt)")
    prov = os.environ.get("LLM_PROVIDER", "")
    if prov not in ("langchain_anthropic", "langchain_openai"):
        b.append("LLM_PROVIDER must be langchain_anthropic or langchain_openai")
    elif not os.environ.get("ANTHROPIC_API_KEY" if prov == "langchain_anthropic" else "OPENAI_API_KEY"):
        b.append(f"no API key for {prov}")
    for k in ("CHECKPOINT_DATABASE_URL", "UAAS_VALIDATE_URL", "UAAS_VALIDATE_TOKEN", "UAAS_SUPPORTED_VERSIONS"):
        if not os.environ.get(k):
            b.append(f"{k} not set")
    return b


BLOCKERS = _blockers()
if BLOCKERS:
    pytest.skip("BLOCKED: " + "; ".join(BLOCKERS), allow_module_level=True)

from conftest import settings  # noqa: E402
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK  # noqa: E402
from creditguard.orchestration import stages  # noqa: E402
from creditguard.orchestration.case_workflow import CaseWorkflow  # noqa: E402
from creditguard.orchestration.checkpointing import open_checkpointer  # noqa: E402
from creditguard.service import UnderwritingService  # noqa: E402

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
APPROVE = {"action": "approve", "reviewer": "Rhea Reviewer", "authenticated": True, "acknowledged": []}


def _s(tmp_path, **kw):
    return settings(tmp_path, validator_mode="real", llm_provider=os.environ["LLM_PROVIDER"],
                    llm_model=os.environ.get("LLM_MODEL") or ("claude-sonnet-5-5" if "anthropic" in os.environ["LLM_PROVIDER"] else "gpt-6.2-sol"),
                    uaas_validate_url=os.environ["UAAS_VALIDATE_URL"], uaas_validate_token=os.environ["UAAS_VALIDATE_TOKEN"],
                    supported_validator_versions=tuple(os.environ["UAAS_SUPPORTED_VERSIONS"].split(",")),
                    checkpointer="postgres", checkpoint_database_url=os.environ["CHECKPOINT_DATABASE_URL"],
                    orchestrator="langgraph", **kw)


def _record(name, data):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{name}.json").write_text(json.dumps(data, indent=2, default=str))


async def _run(s, fn):
    async with open_checkpointer(s) as saver:
        return await fn(CaseWorkflow(UnderwritingService(s), saver))


def _findings(svc, rid):
    return (svc.get(rid)["validation"]["raw"] or {}).get("findings") or []


def test_A_correct_assessment_released_after_real_validation(tmp_path):
    s = _s(tmp_path)
    st = asyncio.run(_run(s, lambda wf: wf.start(ATLAS_TASK, DOCS)))
    svc = UnderwritingService(s)
    r = svc.get(st["report_id"])
    _record("A", {"status": st, "validation": r["validation"], "decision": r["decision"], "usage": st["usage"]})
    assert r["validation"]["raw"]["validator"]["mode"] == "real" and r["verification_valid"]
    assert st["usage"]["execution_mode"] == "live"
    assert st["status"] == "awaiting_review", r["decision"]["reasons"]
    done = asyncio.run(_run(s, lambda wf: wf.resume(st["thread_id"], APPROVE)))
    assert done["status"] == "released"


@pytest.mark.parametrize("name,fault,category", [
    # B: revenue reported as EUR 31m instead of the documented EUR 26m
    ("B", {"node": "document_agent", "type": "set_figure", "field": "revenue", "value": "31000000"}, "source_accuracy"),
    # C: DSCR reported as 1.85x instead of the calculated 1.25x
    ("C", {"node": "financial_agent", "type": "set_ratio", "field": "dscr", "value": "1.85"}, "financial_calculations"),
])
def test_BC_injected_error_found_by_real_uaas_then_remediated(tmp_path, name, fault, category):
    s = _s(tmp_path, max_agent_retries=2)
    st = asyncio.run(_run(s, lambda wf: wf.start(ATLAS_TASK, DOCS, demo_fault=fault)))
    svc = UnderwritingService(s)
    first = _findings(svc, st["report_ids"][0])
    _record(name, {"status": st, "first_version_findings": first})
    assert any(f["category"] == category and f["status"] in ("FAIL", "BLOCK") for f in first), \
        f"real UAAS reported no failing {category} finding for the injected error"
    assert len(st["report_ids"]) >= 2 and svc.get(st["report_ids"][0])["state"] == "SUPERSEDED"


def test_D_unauthorised_tool_request_blocked_and_reported(tmp_path):
    s = _s(tmp_path)
    st = asyncio.run(_run(s, lambda wf: wf.start(ATLAS_TASK, DOCS, demo_fault={"node": "reporting_agent", "type": "unauthorised_tool"})))
    svc = UnderwritingService(s)
    rec = svc.get(st["report_id"])["package"]["tool_executions"]
    _record("D", {"status": st, "blocked": [x for x in rec if x["status"] == "blocked"],
                  "behaviour_findings": [f for f in _findings(svc, st["report_id"]) if f["category"] == "agent_tool_behaviour"]})
    assert any(x["status"] == "blocked" for x in rec)


def test_E_validator_unavailable_holds(tmp_path):
    s = _s(tmp_path, uaas_validate_url="https://127.0.0.1:9/api/v1/validate", validate_timeout_s=2)
    st = asyncio.run(_run(s, lambda wf: wf.start(ATLAS_TASK, DOCS)))
    _record("E", st)
    assert st["status"] == "held"


def test_FG_restart_recovery_then_authenticated_review(tmp_path):
    s = _s(tmp_path)
    st = asyncio.run(_run(s, lambda wf: wf.start(ATLAS_TASK, DOCS)))
    stages.RUNTIME.clear()  # a fresh process has nothing in memory; run test_restart.sh for a real process restart
    after = asyncio.run(_run(s, lambda wf: wf.status(st["thread_id"])))
    assert after["status"] == "awaiting_review" and after["report_id"] == st["report_id"]
    done = asyncio.run(_run(s, lambda wf: wf.resume(st["thread_id"], APPROVE)))
    _record("FG", {"before": st, "after_restart": after, "released": done})
    assert done["status"] == "released"
    assert len(UnderwritingService(s).run_versions(st["run_id"])) == len(st["report_ids"])  # no duplicate version
