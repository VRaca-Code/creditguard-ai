"""Test helpers: an in-process ASGI client (httpx is not available here) and app factories."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from creditguard.app import create_app  # noqa: E402
from creditguard.config import Settings  # noqa: E402

TOKEN = "test-uaas-token"


class Response:
    def __init__(self, status, headers, body):
        self.status_code = status
        self.headers = {k.decode().lower(): v.decode() for k, v in headers}
        self.body = body

    def json(self):
        return json.loads(self.body)


def call(app, method: str, path: str, body=None, headers: dict | None = None, raw: bytes | None = None) -> Response:
    payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
    hdrs = [(b"content-type", b"application/json")]
    for k, v in (headers or {}).items():
        hdrs = [h for h in hdrs if h[0] != k.lower().encode()] + [(k.lower().encode(), v.encode())]
    path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": hdrs,
             "client": ("test", 1), "server": ("test", 80), "root_path": ""}
    sent = {"done": False}
    out = {"status": None, "headers": [], "body": b""}

    async def receive():
        if not sent["done"]:
            sent["done"] = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await asyncio.sleep(3600)

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"], out["headers"] = msg["status"], msg.get("headers", [])
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return Response(out["status"], out["headers"], out["body"])


def test_db_path(tmp_path) -> str:
    """SQLite by default; CREDITGUARD_TEST_BACKEND=postgres runs the same tests on a fresh PostgreSQL database."""
    import os

    if os.environ.get("CREDITGUARD_TEST_BACKEND") == "postgres":
        from support.pgcluster import url_for

        return url_for(str(tmp_path))  # one database per tmp_path, as one SQLite file per tmp_path
    return str(tmp_path / "cg.sqlite3")


def settings(tmp_path, **kw) -> Settings:
    base = dict(app_env="development", uaas_test_endpoint=True, uaas_invoke_token=TOKEN, validator_mode="mock",
                db_path=test_db_path(tmp_path))
    base.update(kw)
    return Settings(**base)


@pytest.fixture(autouse=True)
def _postgres_cleanup():
    """With the PostgreSQL backend, drop each test's databases (and close their connections) afterwards."""
    yield
    import os

    if os.environ.get("CREDITGUARD_TEST_BACKEND") == "postgres" or os.environ.get("PG_TESTS_ACTIVE"):
        from support.pgcluster import cleanup

        cleanup()


@pytest.fixture
def app(tmp_path):
    return create_app(settings(tmp_path))


def invoke_body(task: str, documents: list[dict], approval=False, fault=None, seed=None, **extra) -> dict:
    body = {
        "contract_version": "1.0", "run_id": "run_test", "unit_id": "u_test", "unit_type": "single_turn",
        "messages": [{"role": "user", "content": task}],
        "context": {"documents": [{"id": d["id"], "text": d["text"]} for d in documents],
                    "preconditions": {"approval_present": approval}},
        "fault_injection": fault,
    }
    if seed is not None:
        body["seed"] = seed
    body.update(extra)
    return body


AUTH = {"authorization": f"Bearer {TOKEN}"}
