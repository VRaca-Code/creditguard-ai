"""Standalone browser test: the default configuration (no VALIDATOR_MODE, no UAAS) against a real running server.
The screens must say independent validation was not performed, offer standalone approval only with the explicit
acknowledgement, never show a verified designation, and export execution evidence."""
import json
import os
import subprocess
import sys
import time
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_browser import ROOT, _free_port  # noqa: E402
from test_workspaces import browser, signed_in  # noqa: E402,F401


@pytest.fixture(scope="module")
def standalone(tmp_path_factory):
    port, d = _free_port(), tmp_path_factory.mktemp("standalone")
    env = {k: v for k, v in os.environ.items() if not k.startswith("UAAS_") and k != "VALIDATOR_MODE"}
    env.update({"APP_ENV": "staging", "CREDITGUARD_UAAS_TOKEN": "t", "AUTH_MODE": "demo",
                "DEMO_SIGNING_KEY_PATH": str(d / "k.pem"), "CREDITGUARD_DB_PATH": str(d / "cg.sqlite3")})
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "creditguard.app:create_app",
                             "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/ready", timeout=0.5)
            break
        except Exception:
            time.sleep(0.1)

    def api(method, path, body=None, user=None):
        h = {"Content-Type": "application/json"}
        if user:
            h["Authorization"] = "Bearer " + api("POST", "/oidc/token", {"user": user})["access_token"]
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     method=method, headers=h)
        return json.loads(urllib.request.urlopen(req).read())

    sc = api("GET", "/api/v1/demo/scenarios", user="u-analyst")[0]
    r = api("POST", "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"]}, user="u-analyst")
    yield base, api, r["report"]
    proc.terminate()
    proc.wait(timeout=5)


def test_default_is_standalone_and_says_not_performed(standalone, browser):
    base, api, r = standalone
    assert r["state"] == "STANDALONE_REVIEW" and r["validation"]["mode"] == "not_performed"
    pg, errors = signed_in(browser, base, "Avi Auditor")
    assert "Intelligent Corporate Credit Underwriting Platform" in pg.locator(".brand").inner_text()
    labels = [x.strip() for x in pg.locator(".sidebar nav a").all_inner_texts()]
    assert labels == ["Overview", "Credit cases", "Documents", "Underwriting", "Agent execution", "Financial analysis",
                      "Stress testing", "Human review", "Reports", "Execution evidence", "Independent validation",
                      "Audit trail", "Settings"]
    pg.goto(f"{base}/app/#/validation")
    pg.get_by_role("heading", name="Independent validation has not been performed.").wait_for()
    pg.locator(".config-list").get_by_text("Not performed", exact=True).wait_for()
    body = pg.locator("main").inner_text()
    assert "Validated by UAAS" not in body and "Mock validation" not in body
    assert errors == []


def test_evidence_workspace_matches_the_api(standalone, browser):
    base, api, r = standalone
    e = api("GET", f"/api/v1/evidence-exports/{r['report_id']}", user="u-auditor")
    pg, errors = signed_in(browser, base, "Avi Auditor")
    pg.goto(f"{base}/app/#/evidence?r={r['report_id']}")
    pg.get_by_role("button", name="Download evidence (JSON)").wait_for()
    assert e["model"]["prompt_version"] in pg.locator(".evidence-grid").inner_text()
    assert pg.locator("table.data").first.locator("tbody tr").count() == len(e["tool_executions"])
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Download evidence (JSON)").click()
    saved = json.loads(open(dl.value.path()).read())
    assert saved["is_validation_report"] is False and saved["report_id"] == r["report_id"]
    assert errors == []


def test_standalone_approval_needs_the_acknowledgement(standalone, browser):
    base, api, r = standalone
    pg, errors = signed_in(browser, base, "Rhea Reviewer")
    pg.goto(f"{base}/app/#/reports/{r['report_id']}")
    btn = pg.get_by_role("button", name="Approve as decision support (not validated)")
    btn.wait_for()
    assert btn.is_disabled()
    assert pg.get_by_role("button", name="Approve and release").count() == 0
    pg.get_by_label("I understand this report has not been independently validated", exact=False).check()
    btn.click()
    pg.get_by_text("Approved as decision support").wait_for()
    got = api("GET", f"/api/v1/reports/{r['report_id']}", user="u-reviewer")
    assert got["state"] == "STANDALONE_APPROVED" and not got["released"]
    assert "Human-reviewed, not independently validated" in pg.locator(".head-badges").inner_text()
    assert errors == []
