"""Offline HTTP acceptance for standalone LangGraph review and exports."""
import json
import os

import pytest

from creditguard.orchestration import langgraph_available

from fastapi.testclient import TestClient

from conftest import settings
from creditguard.api.fastapi_app import create_app
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.validation.package import payload_sha256


def test_standalone_review_and_exports(tmp_path):
    if not langgraph_available():
        if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
            pytest.fail("LangGraph is required but unavailable")
        pytest.skip("Optional LangGraph dependencies unavailable")

    s = settings(
        tmp_path,
        validator_mode="not_performed",
        orchestrator="langgraph",
        checkpointer="sqlite",
        llm_provider="deterministic",
        auth_mode="demo",
        demo_key_path=str(tmp_path / "k.pem"),
        uaas_test_endpoint=False,
        durable_workflow=True,
    )

    with TestClient(create_app(s)) as client:
        def tok(user):
            response = client.post("/oidc/token", json={"user": user})
            assert response.status_code == 200
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        analyst = tok("u-analyst")
        reviewer = tok("u-reviewer")
        auditor = tok("u-auditor")
        docs = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]

        events = []
        with client.stream(
            "POST", "/api/v2/cases?stream=true",
            json={"task": ATLAS_TASK, "documents": docs},
            headers=analyst,
        ) as response:
            assert response.status_code == 200
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

        assert not any(e.get("type") == "error" for e in events), events
        thread = next(e["thread_id"] for e in events if e.get("type") == "started")

        response = client.get(f"/api/v2/cases/{thread}", headers=reviewer)
        assert response.status_code == 200
        state = response.json()
        assert state["status"] == "awaiting_standalone_review"
        assert state["next"] == ["human_review"]
        assert state["interrupt"]["independent_validation"] == "NOT_PERFORMED"
        rid = state["report_id"]

        review = {"action": "approve", "acknowledge_not_validated": True}

        other_analyst = tok("u-other-analyst")
        other_reviewer = tok("u-other-reviewer")
        base = f"/api/v2/cases/{thread}"

        for suffix in ("", "/history", "/events"):
            response = client.get(base + suffix, headers=other_analyst)
            assert response.status_code == 404, response.text
            assert rid not in response.text

        for suffix in ("/cancel", "/recover"):
            response = client.post(base + suffix, headers=other_analyst)
            assert response.status_code == 404, response.text

        response = client.post(
            base + "/review", json=review, headers=other_reviewer
        )
        assert response.status_code == 404, response.text

        missing = "/api/v2/cases/nonexistent-security-case"
        for suffix in ("", "/history", "/events"):
            assert client.get(
                missing + suffix, headers=analyst
            ).status_code == 404

        for suffix in ("/cancel", "/recover"):
            assert client.post(
                missing + suffix, headers=analyst
            ).status_code == 404

        assert client.get(
            base + "/history", headers=auditor
        ).status_code == 200
        assert client.get(
            base + "/events", headers=auditor
        ).status_code == 200

        after_denials = client.get(base, headers=reviewer)
        assert after_denials.status_code == 200
        assert after_denials.json() == state

        denied = client.post(
            f"/api/v2/cases/{thread}/review", json=review, headers=analyst
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"

        unchanged = client.get(f"/api/v2/cases/{thread}", headers=reviewer)
        assert unchanged.status_code == 200
        assert unchanged.json()["status"] == "awaiting_standalone_review"

        approved = client.post(
            f"/api/v2/cases/{thread}/review", json=review, headers=reviewer
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "standalone_approved"

        final = client.get(f"/api/v2/reports/{rid}", headers=reviewer)
        assert final.status_code == 200
        assert final.json()["state"] == "STANDALONE_APPROVED"
        assert not final.json()["released"]

        pdf = client.get(f"/api/v1/reports/{rid}/export.pdf", headers=reviewer)
        assert pdf.status_code == 200
        assert pdf.content[:4] == b"%PDF"

        report = client.get(f"/api/v1/reports/{rid}/export.json", headers=reviewer)
        assert report.status_code == 200
        assert report.json()["validation_banner"].startswith(
            "Independent validation: Not performed."
        )

        evidence = client.get(f"/api/v2/evidence-exports/{rid}", headers=auditor)
        assert evidence.status_code == 200
        ev = evidence.json()
        assert ev["is_validation_report"] is False
        assert ev["model"]["live_llm_execution"] is False
        assert ev["thread_id"] == thread
        assert ev["independent_validation"]["status"] == "NOT_PERFORMED"
        assert ev["human_review"]["standalone_review"]
        assert ev["tool_executions"]
        assert all(t["started_at"] and t["completed_at"] for t in ev["tool_executions"])

        body = {k: v for k, v in ev.items() if k != "integrity"}
        assert ev["integrity"]["evidence_sha256"] == payload_sha256(body)


@pytest.mark.parametrize("stream", [False, True])
def test_portfolio_workflow_quota(tmp_path, stream):
    from creditguard.db import open_database
    from creditguard.persistence.portfolio_quotas import PortfolioQuotaStore

    if not langgraph_available():
        if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
            pytest.fail("LangGraph is required but unavailable")
        pytest.skip("Optional LangGraph dependencies unavailable")

    s = settings(
        tmp_path,
        portfolio_mode=True,
        app_env="staging",
        validator_mode="not_performed",
        orchestrator="langgraph",
        checkpointer="sqlite",
        llm_provider="deterministic",
        auth_mode="demo",
        demo_key_path=str(tmp_path / "portfolio.pem"),
        uaas_test_endpoint=False,
        durable_workflow=True,
        portfolio_daily_limit=1,
        portfolio_concurrent_limit=1,
        portfolio_llm_attempt_limit=12,
    )

    docs = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
    payload = {"task": ATLAS_TASK, "documents": docs}

    with TestClient(create_app(s)) as client:
        issued = client.post("/oidc/token", json={"user": "u-analyst"})
        assert issued.status_code == 200
        headers = {
            "Authorization": "Bearer " + issued.json()["access_token"]
        }

        if stream:
            events = []
            with client.stream(
                "POST", "/api/v2/cases?stream=true",
                json=payload, headers=headers,
            ) as response:
                assert response.status_code == 200
                for line in response.iter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))

            assert not any(e.get("type") == "error" for e in events), events
            thread = next(
                e["thread_id"] for e in events
                if e.get("type") == "started"
            )
        else:
            response = client.post(
                "/api/v2/cases", json=payload, headers=headers
            )
            assert response.status_code == 200, response.text
            thread = response.json()["thread_id"]

        response = client.get(
            f"/api/v2/cases/{thread}", headers=headers
        )
        assert response.status_code == 200
        state = response.json()
        assert state["status"] == "awaiting_standalone_review"
        assert state["interrupt"]["independent_validation"] == "NOT_PERFORMED"

        store = PortfolioQuotaStore(open_database(s.db_path))
        execution = store.execution(thread)
        assert execution is not None
        assert 0 < execution["llm_attempts"] <= 12
        assert execution["finished_at"] is not None

        for endpoint in (
            "/api/v2/cases",
            "/api/v2/cases?stream=true",
        ):
            denied = client.post(
                endpoint, json=payload, headers=headers
            )
            assert denied.status_code == 429, denied.text
            assert denied.json()["code"] == "portfolio_quota_exceeded"
            assert "text/event-stream" not in denied.headers["content-type"]

        rid = state["report_id"]
        report = client.get(
            f"/api/v2/reports/{rid}", headers=headers
        )
        assert report.status_code == 200
        assert not report.json()["released"]

        for suffix in ("/review", "/recover"):
            denied = client.post(
                f"/api/v2/cases/{thread}" + suffix,
                headers=headers,
            )
            assert denied.status_code == 403
