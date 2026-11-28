"""Phase 4 browser tests: the enterprise workspaces against a real running server (AUTH_MODE=demo, real RS256
sign-in), with data created through the API. No screen is checked against hard-coded values: each assertion
compares the page with what the API returned for the same records."""
import json
import os
import subprocess
import sys
import time
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_browser import REQUIRED, ROOT, _free_port, pw  # noqa: E402,F401  (same Playwright requirement rules)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    port, d = _free_port(), tmp_path_factory.mktemp("demo")
    env = {**os.environ, "APP_ENV": "staging", "CREDITGUARD_UAAS_TOKEN": "t", "VALIDATOR_MODE": "mock", "AUTH_MODE": "demo",
           "DEMO_SIGNING_KEY_PATH": str(d / "k.pem"), "CREDITGUARD_DB_PATH": str(d / "cg.sqlite3")}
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
    good = api("POST", "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"]}, user="u-analyst")
    fixed = api("POST", "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"],
                                                "demo_fault": {"node": "financial_agent", "type": "corrupt_output"}},
                user="u-analyst")
    yield base, api, good["report"], fixed
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:
            if REQUIRED:
                pytest.fail(f"Chromium is required in this environment but not available: {exc}")
            pytest.skip(f"Chromium not available: {exc}")
        yield b
        b.close()


def signed_in(browser, base, name):
    pg = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(base + "/app/")
    pg.get_by_role("button", name=name).click()
    pg.get_by_role("heading", name="Overview").wait_for()
    return pg, errors


def test_sign_in_and_every_section_renders(demo, browser):
    base, api, *_ = demo
    pg, errors = signed_in(browser, base, "Avi Auditor")
    assert "Avi Auditor" in pg.locator(".who").inner_text()
    for label, heading in [("Credit cases", "Credit cases"), ("Documents", "Documents and evidence"),
                           ("Underwriting", None), ("Agent execution", "Agent execution"),
                           ("Independent validation", "Independent validation"), ("Financial analysis", "Financial analysis"),
                           ("Stress testing", "Stress testing"), ("Human review", "Human review"), ("Reports", None),
                           ("Execution evidence", "Execution evidence"), ("Audit trail", "Audit trail"), ("Settings", "Settings"),
                           ("Overview", "Overview")]:
        pg.locator(".sidebar nav").get_by_role("link", name=label, exact=True).click()
        if heading:
            pg.get_by_role("heading", name=heading, exact=True).wait_for()
    assert errors == []


def test_overview_numbers_match_the_api(demo, browser):
    base, api, *_ = demo
    d = api("GET", "/api/v1/dashboard", user="u-reviewer")
    pg, errors = signed_in(browser, base, "Rhea Reviewer")
    tile = lambda label: pg.locator(".stat", has_text=label).locator(".stat-value").inner_text()  # noqa: E731
    assert tile("Report versions") == str(d["reports"]) and tile("Awaiting human review") == str(d["awaiting_review"])
    assert errors == []


def test_validation_workspace_shows_mock_label_and_remediation(demo, browser):
    base, api, good, fixed = demo
    pg, errors = signed_in(browser, base, "Rhea Reviewer")
    pg.goto(f"{base}/app/#/validation?r={fixed['versions'][-1]}")
    pg.get_by_role("heading", name="Independent validation has not been performed.").wait_for()
    pg.locator("summary", has_text="Internal development checks (mock, not independent validation)").click()
    pg.get_by_text("Mock validation, not UAAS. These findings are not independent validation.").wait_for()
    assert pg.get_by_text("Validated by UAAS").count() == 0
    pg.get_by_role("tab", name="Financial calculations").click()
    assert pg.locator(".compare").count() == len(good["package"]["calculations"])
    pg.get_by_role("tab", name="Agent tool behaviour").click()
    rows = api("GET", f"/api/v1/reports/{fixed['versions'][-1]}/tool-executions", user="u-reviewer")["count"]
    pg.locator("table.data tbody tr.clickable").first.wait_for()
    assert pg.locator("table.data tbody tr.clickable").count() == rows
    pg.get_by_role("tab", name="Remediation history").click()
    pg.locator(".timeline strong", has_text="Version 1").wait_for()
    pg.locator(".timeline strong", has_text="Version 2").wait_for()
    assert pg.locator(".timeline > li").count() == len(fixed["versions"])
    assert errors == []


def test_stress_test_runs_from_the_browser(demo, browser):
    base, api, good, _ = demo
    pg, errors = signed_in(browser, base, "Ari Analyst")
    pg.goto(f"{base}/app/#/stress?r={good['report_id']}")
    pg.get_by_role("button", name="Run stress test").click()
    pg.get_by_role("heading", name="Revenue down 10%").wait_for()
    expected = api("POST", "/api/v1/stress-tests", {"report_id": good["report_id"]}, user="u-analyst")
    dscr = next(m for m in expected["results"][0]["metrics"] if m["metric"] == "dscr")["stressed"]
    assert pg.locator(".panel", has_text="Revenue down 10%").locator("td.mono").nth(1).inner_text() == dscr
    assert errors == []


def test_evidence_highlight_and_review_separation_of_duties(demo, browser):
    base, api, good, _ = demo
    pg, errors = signed_in(browser, base, "Ari Analyst")
    claim = good["package"]["claims"][0]
    pg.goto(f"{base}/app/#/documents?r={good['report_id']}&claim={claim['claim_id']}")
    assert claim["citation"]["excerpt"] in pg.locator(".ln.hl").inner_text()
    pg.goto(f"{base}/app/#/reports/{good['report_id']}")
    pg.get_by_text("You prepared this assessment, so you cannot approve it.").wait_for()
    assert pg.get_by_role("button", name="Approve and release").is_disabled()
    pg2, errors2 = signed_in(browser, base, "Rhea Reviewer")
    pg2.goto(f"{base}/app/#/reports/{good['report_id']}")
    pg2.get_by_role("button", name="Approve and release").click()
    pg2.get_by_text("Released").first.wait_for()
    r = api("GET", f"/api/v1/reports/{good['report_id']}", user="u-reviewer")
    assert r["state"] == "RELEASED" and r["review"]["reviewer_id"] == "u-reviewer"
    assert errors == [] and errors2 == []


def test_other_organisation_sees_nothing(demo, browser):
    base, *_ = demo
    pg, errors = signed_in(browser, base, "Olu Other")
    tile = pg.locator(".stat", has_text="Report versions").locator(".stat-value").inner_text()
    assert tile == "0"
    assert errors == []
