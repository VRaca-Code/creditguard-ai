"""Browser end-to-end tests: a real server and Chromium via Playwright.

Run: python -m pytest tests/e2e   (needs `pip install playwright && playwright install chromium`).
Skipped where Playwright or its browser is not installed, except when CREDITGUARD_REQUIRE_E2E=1 (set in CI):
then a missing browser is a test failure, so browser tests cannot silently skip (Phase 2.2, 3.4).
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = os.environ.get("CREDITGUARD_REQUIRE_E2E") == "1"
if REQUIRED:
    import playwright.sync_api as pw  # ImportError here fails the CI job
else:
    pw = pytest.importorskip("playwright.sync_api")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    env = {**os.environ, "APP_ENV": "staging", "CREDITGUARD_UAAS_TOKEN": "t", "VALIDATOR_MODE": "mock",
           "CREDITGUARD_DB_PATH": str(tmp_path_factory.mktemp("db") / "cg.sqlite3")}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "creditguard.app:create_app",
                             "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            import urllib.request

            urllib.request.urlopen(base + "/healthz", timeout=0.5)
            break
        except Exception:
            time.sleep(0.1)
    yield base
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # browser binaries not installed
            if REQUIRED:
                pytest.fail(f"Chromium is required in this environment but not available: {exc}")
            pytest.skip(f"Chromium not available: {exc}")
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    yield pg
    assert errors == [], errors
    pg.close()


def _post(base, path, body):
    import json
    import urllib.request

    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def _get(base, path):
    import json
    import urllib.request

    return json.loads(urllib.request.urlopen(base + path, timeout=30).read())


def test_review_screen_shows_mock_label_no_editing_and_releases(server, page):
    sc = _get(server, "/api/v1/demo/scenarios")[0]
    rid = _post(server, "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"]})["versions"][0]
    page.goto(f"{server}/app/#/reports/{rid}")
    page.wait_for_selector(".head-badges")
    assert "Mock validation" in page.locator(".head-badges").inner_text()
    assert "Awaiting review" in page.locator(".head-badges").inner_text()
    assert page.get_by_role("button", name="Edit text").count() == 0  # free-text editing is gone
    page.get_by_label("Add a comment").fill("Headroom is thin.")
    page.get_by_label("Your name").fill("Dana")
    page.get_by_role("button", name="Add comment").click()
    page.wait_for_selector(".comments li")
    assert "Headroom is thin." in page.locator(".commentary").inner_text()
    assert "not validated" in page.locator(".commentary h2").inner_text()
    page.get_by_label("Reviewer", exact=True).fill("Dana")
    page.get_by_role("button", name="Approve and release").click()
    page.wait_for_selector(".released")
    assert "Released" in page.locator(".head-badges").inner_text()


def test_commentary_cannot_state_a_lending_decision(server, page):
    sc = _get(server, "/api/v1/demo/scenarios")[0]
    rid = _post(server, "/api/v1/assessments", {"task": sc["task"], "documents": sc["documents"]})["versions"][0]
    page.goto(f"{server}/app/#/reports/{rid}")
    page.get_by_label("Add a comment").fill("Loan approved.")
    page.get_by_label("Your name").fill("Mallory")
    page.get_by_role("button", name="Add comment").click()
    page.wait_for_selector(".commentary .error")
    assert "lending decision" in page.locator(".commentary .error").inner_text()


def test_fault_demo_shows_caught_and_corrected_versions(server, page):
    page.goto(f"{server}/app/#/demo")
    page.get_by_role("button", name="Inject fault and run").click()
    page.wait_for_selector(".compare")
    text = page.locator(".demo-result").inner_text()
    assert "Version 1, with the fault" in text and "after retry" in text
    assert page.locator(".sheet-line.is-failed").count() >= 1


def test_upload_reads_figures_from_a_pdf(server, page):
    page.goto(f"{server}/app/#/new")
    page.set_input_files("input[type=file]", str(ROOT / "samples" / "atlas-annual-report-2025.pdf"))
    page.wait_for_selector(".doc-read")
    assert "Recognised" in page.locator(".doc-read").first.inner_text()
