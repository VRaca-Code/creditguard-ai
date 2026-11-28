"""ASGI app for the Next.js page harness test: the real CreditGuard app, plus the built harness at /harness."""
import os

from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles


SCRIPTED_NODES = ["initialise_case", "document_ingestion", "document_agent", "research_agent", "financial_completeness",
                  "financial_agent", "risk_agent", "reporting_agent", "finalise_report", "build_validation_package",
                  "call_uaas", "enforcement"]


async def scripted_case_stream(request):
    """TEST DOUBLE for POST /api/v2/cases?stream=true where LangGraph is not installed: a scripted event sequence
    in the exact frame format of creditguard.api.sse.workflow_events (which produces the frames), with a delay
    between events so the test can observe the browser updating while the stream is still open."""
    import asyncio

    from starlette.responses import StreamingResponse

    from creditguard.api.sse import workflow_events

    async def events():
        yield {"type": "started", "thread_id": "case-scripted-0001"}
        for n in SCRIPTED_NODES:
            yield {"type": "progress", "node": n, "phase": "start", "at": 1.0}
            await asyncio.sleep(float(os.environ.get("SCRIPTED_DELAY", "0.15")))
            end = {"type": "progress", "node": n, "phase": "end", "at": 2.0}
            if n == "call_uaas":
                end["validation"] = "not_performed"
            yield end
        yield {"type": "interrupt", "value": [{"action": "review"}]}
        yield {"type": "status", "status": "awaiting_standalone_review", "report_id": None, "next": ["human_review"]}
    return StreamingResponse(workflow_events(events()), media_type="text/event-stream")


class ScriptedOrchestratorConfig:
    """TEST DOUBLE: marks /api/v1/config as offering the (scripted) LangGraph stream, so the Underwriting page enables
    its live-run button. The response says so: orchestrator_note = "scripted stream (test harness)"."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/api/v1/config":
            return await self.app(scope, receive, send)
        import json

        parts = {"start": None, "body": b""}

        async def capture(msg):
            if msg["type"] == "http.response.start":
                parts["start"] = msg
            else:
                parts["body"] += msg.get("body", b"")
                if not msg.get("more_body"):
                    data = json.loads(parts["body"])
                    data.update(orchestrator="langgraph", orchestrator_note="scripted stream (test harness)")
                    body = json.dumps(data).encode()
                    headers = [(k, v) for k, v in parts["start"]["headers"] if k.lower() != b"content-length"]
                    await send({**parts["start"], "headers": headers + [(b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body})
        await self.app(scope, receive, capture)


def create():
    from starlette.routing import Route

    from creditguard.app import create_app

    app = Starlette(routes=[Mount("/harness", StaticFiles(directory=os.environ["HARNESS_DIR"], html=True)),
                             Route("/api/v2/cases", scripted_case_stream, methods=["POST"]),
                             Mount("/", create_app())])
    # only the streaming test opts in; everything else sees the server's real configuration
    return ScriptedOrchestratorConfig(app) if os.environ.get("SCRIPTED_LANGGRAPH") == "1" else app
