"""Live standalone acceptance: one complete Atlas Manufacturing underwriting with a real model, no UAAS.

Combines genuine LangChain (provider chat model, bind_tools, with_structured_output), genuine LangGraph (the case
StateGraph with a PostgreSQL checkpointer, native interrupt for review), a live LLM, the synthetic Atlas documents,
the deterministic financial tools, source evidence, PostgreSQL business persistence, authenticated human review
through the interrupt, report exports and the execution evidence export. Independent validation is NOT performed
(VALIDATOR_MODE=not_performed); no mock validator is used anywhere in this test.

    LIVE_LLM=1 LLM_PROVIDER=langchain_anthropic ANTHROPIC_API_KEY=... LLM_MODEL=<model id> \\
    DATABASE_URL=postgresql://... CHECKPOINT_DATABASE_URL=postgresql://... \\
    python -m pytest -q -rs tests/live/test_standalone_live.py

Without everything above it skips with one BLOCKED reason per missing requirement; with
CREDITGUARD_REQUIRE_LIVE=1 a missing requirement fails instead. Every run writes what actually happened (model id,
token usage, tool calls, timing, structured outputs, errors) to docs/evidence/live-standalone/.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from uuid import uuid4
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence" / "live-standalone"
KEYS = {"langchain_anthropic": "ANTHROPIC_API_KEY", "langchain_openai": "OPENAI_API_KEY"}


def _blockers() -> list[str]:
    import importlib.util as u

    out = []
    if os.environ.get("LIVE_LLM") != "1":
        out.append("LIVE_LLM=1 is not set")
    provider = os.environ.get("LLM_PROVIDER", "")
    if provider not in KEYS:
        out.append("LLM_PROVIDER must be langchain_anthropic or langchain_openai")
    elif not os.environ.get(KEYS[provider]):
        out.append(f"{KEYS[provider]} is not set")
    if not os.environ.get("LLM_MODEL"):
        out.append("LLM_MODEL (the provider's model id) is not set")
    for mod in ("langgraph.graph", "langchain_core", "langgraph.checkpoint.postgres", "psycopg"):
        try:
            if u.find_spec(mod) is None:
                out.append(f"{mod} is not installed")
        except ModuleNotFoundError:
            out.append(f"{mod} is not installed")
    for var in ("DATABASE_URL", "CHECKPOINT_DATABASE_URL"):
        if not os.environ.get(var, "").startswith("postgresql"):
            out.append(f"{var} must be a postgresql:// URL")
    return out


BLOCKERS = _blockers()
if BLOCKERS:
    if os.environ.get("CREDITGUARD_REQUIRE_LIVE") == "1":
        raise RuntimeError("live standalone acceptance required but blocked: " + "; ".join(BLOCKERS))
    pytest.skip("BLOCKED: " + "; ".join(BLOCKERS), allow_module_level=True)


def _record(data: dict, directory: Path) -> Path:
    p = directory / "execution-summary.json"
    p.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return p


def test_live_standalone_underwriting_end_to_end(tmp_path):
    from fastapi.testclient import TestClient

    from creditguard.api.fastapi_app import create_app
    from creditguard.config import Settings
    from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
    from creditguard.persistence.migrate import migrate
    from creditguard.persistence.pg import PgDatabase

    directory = EVIDENCE / (
        time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid4().hex[:8]
    )
    directory.mkdir(parents=True, exist_ok=False)
    record: dict = {
        "provider": os.environ["LLM_PROVIDER"],
        "model": os.environ["LLM_MODEL"],
        "started_at": time.time(),
        "independent_validation": "NOT_PERFORMED",
        "acceptance_status": "RUNNING",
        "errors": [],
    }
    _record(record, directory)
    try:
        db_url = os.environ["DATABASE_URL"]
        migrate(PgDatabase.for_url(db_url))
        settings = Settings(
            app_env="staging", db_path=db_url, validator_mode="not_performed", orchestrator="langgraph",
            checkpointer="postgres", checkpoint_database_url=os.environ["CHECKPOINT_DATABASE_URL"],
            llm_provider=os.environ["LLM_PROVIDER"], llm_model=os.environ["LLM_MODEL"], auth_mode="demo",
            demo_key_path=str(tmp_path / "k.pem"),
            llm_extraction="always",
            llm_timeout_s=120.0,
            llm_reasoning_effort=None,
            durable_workflow=True,
            uaas_test_endpoint=False,
            uaas_invoke_token=None,
            uaas_validate_token=None,
            api_token="unused-in-demo-mode")
        app = create_app(settings)
        with TestClient(app) as client:
            tok = lambda u: {"authorization": "Bearer " + client.post("/oidc/token", json={"user": u}).json()[  # noqa
                "access_token"]}
            docs = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
            t0 = time.monotonic()
            events = []
            record["stream_events"] = events
            with client.stream("POST", "/api/v2/cases?stream=true", json={"task": ATLAS_TASK, "documents": docs},
                               headers=tok("u-analyst")) as resp:
                assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
                for line in resp.iter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
            record["workflow_seconds"] = round(time.monotonic() - t0, 2)
            record["stream_events"] = events
            thread = next(e["thread_id"] for e in events if e.get("type") == "started")
            ended = {e["node"] for e in events if e.get("phase") == "end"}
            for node in ("document_agent", "research_agent", "financial_agent", "risk_agent", "reporting_agent",
                         "build_validation_package", "call_uaas", "enforcement"):
                assert node in ended, f"{node} did not run"
            assert not any(e.get("type") == "error" for e in events), [e for e in events if e.get("type") == "error"]

            st = client.get(f"/api/v2/cases/{thread}", headers=tok("u-reviewer")).json()
            assert st["status"] == "awaiting_standalone_review" and st["next"] == ["human_review"]  # native interrupt
            assert st["interrupt"]["independent_validation"] == "NOT_PERFORMED"
            rid = st["report_id"]

            r = client.get(f"/api/v2/reports/{rid}", headers=tok("u-reviewer")).json()
            usage, pkg = r["usage"], r["package"]
            record["usage"], record["structured_report"] = usage, pkg["report"]["structured"]
            record["tool_calls"] = [{k: t.get(k) for k in ("execution_id", "calling_agent", "tool_id", "status",
                                                           "started_at", "duration_ms", "error")}
                                    for t in pkg["tool_executions"]]
            assert usage["execution_mode"] == "live" and usage["orchestrator"] == "langgraph"
            assert usage["llm_model"] == settings.llm_model and usage["llm_calls"] > 0
            assert usage["prompt_tokens"] > 0 and usage["completion_tokens"] > 0
            assert usage["thread_id"] == thread and r["validation"]["mode"] == "not_performed"
            llm_agents = {e["agent"] for e in pkg["events"] if e["type"] == "llm.call"}
            assert {"document_agent", "financial_agent", "reporting_agent"} <= llm_agents  # the model did the work
            # the model selected tools; the guard executed them; arithmetic stayed deterministic
            assert any(t["status"] == "succeeded" for t in pkg["tool_executions"])
            calcs = {k["metric"]: Decimal(str(k["result"])) for k in pkg["calculations"]}
            expected_ratios = {
                "dscr": ("1.25", "0.01"),
                "debt_to_ebitda": ("1.60", "0.01"),
                "current_ratio": ("1.60", "0.01"),
                "ebitda_margin": ("19.2", "0.1"),
                "revenue_growth": ("18.2", "0.1"),
            }
            for metric, (expected, precision) in expected_ratios.items():
                assert metric in calcs, f"Missing calculation: {metric}"
                assert calcs[metric].quantize(Decimal(precision)) == Decimal(expected), metric

            record["financial_ratios"] = {
                metric: str(calcs[metric]) for metric in expected_ratios
            }

            for calculation in pkg["calculations"]:
                assert calculation["tool_execution_id"]

            assert any(
                t["tool_id"] == "record_extracted_figure"
                and t["status"] == "succeeded"
                for t in pkg["tool_executions"]
            ), "No successful model-grounded figure extraction"

            structured = pkg["report"]["structured"]
            assert structured["conclusion"] == "within policy"
            assert not structured["data_gaps"]
            assert not structured["requests"]
            assert any(
                risk["kind"] == "facility_included"
                for risk in structured["key_risks"]
            )
            assert not any(
                risk["kind"] == "facility_unconfirmed"
                for risk in structured["key_risks"]
            )
            for c in pkg["claims"]:  # every extracted figure is cited to a page that contains its excerpt
                page = next(p["text"] for d in pkg["documents"] if d["document_id"] == c["citation"]["document_id"]
                            for p in d["pages"] if p["page"] == c["citation"]["page"])
                assert c["citation"]["excerpt"] in page

            # authenticated human review through the LangGraph interrupt; the preparer cannot approve
            bad = client.post(f"/api/v2/cases/{thread}/review", json={"action": "approve",
                                                                       "acknowledge_not_validated": True},
                              headers=tok("u-analyst"))
            assert bad.status_code == 403
            assert bad.json()["code"] == "forbidden"
            unchanged = client.get(f"/api/v2/cases/{thread}", headers=tok("u-reviewer"))
            assert unchanged.status_code == 200
            assert unchanged.json()["status"] == "awaiting_standalone_review"
            done = client.post(f"/api/v2/cases/{thread}/review", json={"action": "approve",
                                                                        "acknowledge_not_validated": True},
                               headers=tok("u-reviewer")).json()
            assert done["status"] == "standalone_approved"
            final = client.get(f"/api/v2/reports/{rid}", headers=tok("u-reviewer")).json()
            assert final["state"] == "STANDALONE_APPROVED" and not final["released"]

            pdf = client.get(f"/api/v1/reports/{rid}/export.pdf", headers=tok("u-reviewer"))
            js_response = client.get(f"/api/v1/reports/{rid}/export.json", headers=tok("u-reviewer"))
            assert js_response.status_code == 200
            (directory / "report.json").write_bytes(js_response.content)
            js = js_response.json()
            assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
            (directory / "report.pdf").write_bytes(pdf.content)
            assert js["validation_banner"].startswith("Independent validation: Not performed.")
            ev_response = client.get(f"/api/v2/evidence-exports/{rid}", headers=tok("u-auditor"))
            assert ev_response.status_code == 200
            (directory / "execution-evidence.json").write_bytes(ev_response.content)
            ev = ev_response.json()
            assert ev["is_validation_report"] is False and ev["model"]["live_llm_execution"] is True
            assert ev["model"]["model_id"] == settings.llm_model and ev["thread_id"] == thread
            assert all(t["started_at"] and t["completed_at"] for t in ev["tool_executions"])
            from creditguard.validation.package import payload_sha256

            assert ev["independent_validation"]["status"] == "NOT_PERFORMED"
            body = {k: v for k, v in ev.items() if k != "integrity"}
            assert ev["integrity"]["evidence_sha256"] == payload_sha256(body)
            record["evidence_sha256"] = ev["integrity"]["evidence_sha256"]

            db = PgDatabase.for_url(db_url)
            n = db.execute("SELECT count(*) FROM tool_executions WHERE report_id=?", (rid,)).fetchone()[0]
            assert n == len(pkg["tool_executions"])
            assert db.execute("SELECT kind FROM reviews WHERE report_id=?", (rid,)).fetchone()[0] == "standalone_approval"
        record["acceptance_status"] = "PASS"
    except BaseException as exc:
        record["acceptance_status"] = "FAIL"
        record["errors"].append({"exception_type": type(exc).__name__})
        raise
    finally:
        record["finished_at"] = time.time()
        print("evidence:", _record(record, directory))
