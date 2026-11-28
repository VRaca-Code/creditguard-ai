"""The Next.js workspace pages (web/app), rendered in Chromium against the real backend through the test harness
(web/tests/harness). Real: the page components, the API client, SSE parser, live-run store, formatting, React 19,
the compiled Tailwind CSS and every backend response. Stand-ins: Next.js routing, TanStack Query, React Flow,
Recharts, lucide and Radix (see web/tests/harness/shims/README.md). Every assertion compares the screen with what
the API returns for the same records."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_browser import ROOT, _free_port  # noqa: E402

HARNESS = ROOT / "web" / "tests" / "harness" / "build.sh"


def _blocked():
    if not shutil.which("node"):
        return "node is not installed"
    if not os.path.exists("/opt/npm-tools/node_modules/react-dom") and not os.environ.get("HARNESS_NODE_PATH"):
        return "react and react-dom are not available to bundle the harness"
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        return "playwright is not installed"
    return None


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    why = _blocked()
    if why:
        pytest.skip(f"BLOCKED: {why}")
    d = tmp_path_factory.mktemp("harness")
    subprocess.run(["sh", str(HARNESS), str(d / "web")], check=True, capture_output=True, timeout=300)
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("UAAS_") and k != "VALIDATOR_MODE"}
    env.update({"APP_ENV": "staging", "CREDITGUARD_UAAS_TOKEN": "t", "AUTH_MODE": "demo", "HARNESS_DIR": str(d / "web"),
                "DEMO_SIGNING_KEY_PATH": str(d / "k.pem"), "CREDITGUARD_DB_PATH": str(d / "cg.sqlite3"),
                "SCRIPTED_LANGGRAPH": "1", "PYTHONPATH": f"{ROOT}:{ROOT / 'tests' / 'e2e'}"})
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "_harness_server:create", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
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
    atlas = api("POST", "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"]}, user="u-analyst")
    yield base, api, atlas["report"]
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture
def page(site):
    from playwright.sync_api import sync_playwright

    base = site[0]
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and errors.append(m.text))

        def sign_in(name):
            pg.goto(f"{base}/harness/#/sign-in")
            pg.get_by_role("button", name=name).click()
            pg.wait_for_function("location.hash === '#/overview'")
        pg.sign_in, pg.base, pg.errors = sign_in, base, errors
        yield pg
        b.close()


def test_shell_navigation_and_overview_match_the_api(site, page):
    base, api, r = site
    page.sign_in("Rhea Reviewer")
    nav = [x.strip() for x in page.locator("nav[aria-label=Workspaces] a").all_inner_texts()]
    assert nav == ["Overview", "Credit cases", "Documents", "Underwriting", "Agent execution", "Financial analysis",
                   "Stress testing", "Human review", "Reports", "Execution evidence", "Independent validation",
                   "Audit trail", "Settings"]
    assert "Intelligent Corporate Credit Underwriting Platform" in page.locator("aside").inner_text()
    page.get_by_text("Independent validation: Not performed. Reports are human-reviewed decision support").wait_for()
    d = api("GET", "/api/v1/dashboard", user="u-reviewer")
    stat = page.locator("text=Report versions").locator("..")
    stat.get_by_text(str(d["reports"]), exact=True).wait_for()
    header = page.locator("header").inner_text()
    assert "Deterministic stand-in, no live model" in header and "SQLite (development)" in header
    assert page.errors == []


def test_documents_evidence_search_and_cited_figures(site, page):
    base, api, r = site
    page.sign_in("Avi Auditor")
    page.goto(f"{base}/harness/#/documents?r={r['report_id']}")
    page.get_by_label("Search the stored documents").fill("cash flow available for debt service")
    page.get_by_role("button", name="Search").click()
    page.get_by_text("Methods: keyword: sqlite-term-overlap; semantic: python-cosine").wait_for()
    first = page.locator("ol li").first.inner_text()
    hits = api("GET", "/api/v1/evidence/search?query=cash%20flow%20available%20for%20debt%20service&k=8", user="u-auditor")
    assert first.startswith(f"{hits['hits'][0]['document_id']}, page {hits['hits'][0]['page']}")
    claim = r["package"]["claims"][0]
    page.get_by_role("button", name=claim["field"].replace("_", " ")).first.click()
    assert claim["citation"]["excerpt"] in page.locator(".bg-warn-bg").first.inner_text()
    assert page.errors == []


def test_financial_analysis_shows_the_deterministic_ratios(site, page):
    base, api, r = site
    page.sign_in("Rhea Reviewer")
    page.goto(f"{base}/harness/#/financials?r={r['report_id']}")
    row = page.locator("tr", has_text="dscr")
    row.wait_for()
    calc = next(k for k in r["package"]["calculations"] if k["metric"] == "dscr")
    assert f"{float(calc['result']):.2f}x" in row.inner_text() and "within policy" in row.inner_text()
    assert page.locator("[data-recharts=bar-chart]").get_attribute("data-points") == "3"
    assert page.errors == []


def test_recorded_execution_lists_every_tool_call(site, page):
    base, api, r = site
    page.sign_in("Rhea Reviewer")
    page.goto(f"{base}/harness/#/execution?r={r['report_id']}")
    page.locator("[data-node=risk_agent]").wait_for()
    assert "completed" in page.locator("[data-node=risk_agent]").inner_text()
    assert page.locator("table tbody tr").count() == len(r["package"]["tool_executions"])
    page.locator("[data-node=financial_agent]").click()  # filter the tool calls to one agent
    n = sum(1 for t in r["package"]["tool_executions"] if t["calling_agent"] == "financial_agent")
    assert page.locator("table tbody tr").count() == n
    assert page.errors == []


def test_stress_test_runs_against_the_backend(site, page):
    base, api, r = site
    page.sign_in("Uma Underwriter")
    page.goto(f"{base}/harness/#/stress?r={r['report_id']}")
    page.get_by_role("button", name="Run stress test").click()
    page.get_by_text("DSCR under each scenario").wait_for()
    assert page.locator("text=breach").count() >= 1
    assert page.errors == []


def test_human_review_note_and_standalone_approval(site, page):
    base, api, r = site
    page.sign_in("Ari Analyst")  # the preparer: cannot approve
    page.goto(f"{base}/harness/#/review?r={r['report_id']}")
    page.get_by_text("You prepared this assessment, so you cannot approve it.").wait_for()
    page.sign_in("Rhea Reviewer")
    page.goto(f"{base}/harness/#/review?r={r['report_id']}")
    page.get_by_label("Type").select_option("information_request")
    page.get_by_label("Note", exact=True).fill("Please provide the FY2026 budget.")
    page.get_by_role("button", name="Add note").click()
    page.get_by_text("Please provide the FY2026 budget.").first.wait_for()
    btn = page.get_by_role("button", name="Approve as decision support (not validated)")
    assert btn.is_disabled()
    page.get_by_label("I understand this report has not been independently validated", exact=False).check()
    btn.click()
    page.get_by_text("Human-reviewed, not independently validated.").first.wait_for()
    got = api("GET", f"/api/v1/reports/{r['report_id']}", user="u-reviewer")
    assert got["state"] == "STANDALONE_APPROVED" and got["commentary"][-1]["kind"] == "information_request"
    assert page.errors == []


def test_report_sections_evidence_and_validation_workspaces(site, page):
    base, api, r = site
    page.sign_in("Avi Auditor")
    page.goto(f"{base}/harness/#/reports/{r['report_id']}")
    page.get_by_text("2. Independent validation status").wait_for()
    assert page.locator("section h2").filter(has_text=". ").count() == 20
    page.goto(f"{base}/harness/#/evidence?r={r['report_id']}")
    page.get_by_role("button", name="Download JSON").wait_for()
    ev = api("GET", f"/api/v1/evidence-exports/{r['report_id']}", user="u-auditor")
    assert page.locator("table tbody tr").count() == len(ev["tool_executions"])
    stat = page.locator("main").get_by_text("Independent validation", exact=True).locator("..")  # the Stat card
    assert "Not performed" in stat.inner_text()
    page.goto(f"{base}/harness/#/validation")
    page.get_by_role("heading", name="Independent validation has not been performed.").wait_for()
    body = page.locator("main").inner_text()
    assert "Validated by UAAS" not in body and "Independently validated by UAAS" not in body
    assert page.errors == []


def test_live_stream_is_consumed_as_it_arrives(site, page):
    """SCRIPTED EVENT SOURCE (LangGraph is not installed here; see _harness_server.scripted_case_stream): verifies the
    browser side of live execution: fetch streaming, SSE parsing, the shared live-run store and node states that
    change only when an event arrives. The real LangGraph stream is covered by tests/live/test_standalone_live.py."""
    base, api, r = site
    page.sign_in("Ari Analyst")
    page.evaluate("""() => window.__seenRunning = new Set()""")
    page.goto(f"{base}/harness/#/execution")
    page.add_init_script("")
    js = """async () => {
      const tok = sessionStorage.getItem('cg.token');
      const res = await fetch('/api/v2/cases?stream=true', {method: 'POST', headers: {'content-type': 'application/json',
        authorization: 'Bearer ' + tok}, body: JSON.stringify({task: 't', documents: [{id: 'd', text: 'x'}]})});
      return res.headers.get('content-type');
    }"""
    assert page.evaluate(js).startswith("text/event-stream")
    page.goto(f"{base}/harness/#/underwriting")
    page.get_by_label("Synthetic demonstration case").select_option(index=1)
    page.get_by_role("button", name="Run with LangGraph (live)").click()
    page.wait_for_function("location.hash.startsWith('#/execution')")
    risk = page.locator("[data-node=risk_agent]")
    risk.wait_for()
    page.wait_for_function("document.querySelector('[data-node=risk_agent]').innerText.includes('running')", timeout=15000)
    assert "completed" not in risk.inner_text()  # observed mid-stream: not pre-filled
    page.wait_for_function("document.querySelector('[data-node=human_review]')?.innerText.includes('awaiting review')",
                           timeout=15000)
    assert "completed" in risk.inner_text()
    assert "not performed" in page.locator("[data-node=call_uaas]").inner_text()
    page.get_by_text("status: awaiting_standalone_review").wait_for()
    page.get_by_role("tab", name="Live events").click()
    assert page.get_by_text("Workflow case-scripted-0001 started").count() == 1
    assert page.errors == []
