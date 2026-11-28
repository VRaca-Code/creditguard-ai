"""API v2: case workflows on LangGraph (start, stream, inspect, review, cancel, recover).

    POST /api/v2/cases                      start; with ?stream=1 the response is text/event-stream
    GET  /api/v2/cases/{thread_id}          status, the pending review (interrupt) and the report ids
    GET  /api/v2/cases/{thread_id}/history  checkpoints, most recent first
    POST /api/v2/cases/{thread_id}/review   resume the interrupt: {"action": "approve"|"return", "acknowledged": [...]}
    POST /api/v2/cases/{thread_id}/cancel   cooperative cancellation at the next node
    POST /api/v2/cases/{thread_id}/recover  continue from the last checkpoint after an error or a restart

The reviewer's identity comes from the X-Reviewer-Token header, never from the body (as for v1 release). Without
LangGraph installed every v2 route answers 501; v1 is unchanged.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import AsyncExitStack

from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from .orchestration import langgraph_available


def org_denied(principal, owner_org) -> bool:
    """True if ``principal`` may not see a case of ``owner_org``. With verified identities (demo/oidc) a case is
    visible only inside its organisation; legacy single-token mode has no organisation filter, as in API v1."""
    if principal is None or not getattr(principal, "authenticated", False):
        return False
    return owner_org != principal.org


def case_routes(settings, service, guard, reviewer_identity, read_json, *, workflow_factory=None, available=None):
    """``workflow_factory`` and ``available`` exist for tests that exercise the routes without LangGraph."""
    holder = {"wf": None, "stack": None, "loop": None, "memory": None}
    available = available or langgraph_available

    async def workflow():
        """One workflow per event loop (uvicorn has one). Database-backed savers hold loop-bound connections, so
        they are reopened if the loop changes; the in-memory saver is loop-independent and kept."""
        if workflow_factory is not None:
            return workflow_factory()
        loop = asyncio.get_running_loop()
        if holder["wf"] is not None and holder["loop"] is loop:
            return holder["wf"]
        from .orchestration.case_workflow import CaseWorkflow
        from .orchestration.checkpointing import open_checkpointer

        if settings.checkpointer == "memory":
            if holder["memory"] is None:
                from langgraph.checkpoint.memory import InMemorySaver

                holder["memory"] = InMemorySaver()
            saver = holder["memory"]
        else:
            if holder["stack"] is not None:
                await holder["stack"].aclose()
            stack = AsyncExitStack()
            saver = await stack.enter_async_context(open_checkpointer(settings))
            holder["stack"] = stack
        holder.update(wf=CaseWorkflow(service, saver), loop=loop)
        return holder["wf"]

    def unavailable():
        return JSONResponse({"error": "The LangGraph case workflow is not installed on this server "
                                      "(pip install -r requirements-langgraph.txt). API v1 is available."},
                            status_code=501)

    def needs_langgraph(permission):
        def deco(fn):
            async def wrapper(request: Request):
                if not available():
                    return unavailable()
                return await fn(request)
            wrapper.__name__ = fn.__name__
            return guard(permission=permission)(wrapper)
        return deco

    not_found = {"error": "No case workflow with that id."}

    async def owned_status(request: Request):
        """The case's status if it exists and belongs to the caller's organisation, else None (answered as 404,
        so another organisation's case ids are not disclosed)."""
        try:
            st = await (await workflow()).status(request.path_params["tid"])
        except KeyError:
            return None
        if org_denied(getattr(request.state, "principal", None), st.get("organisation_id")):
            return None
        return st

    @needs_langgraph("case.prepare")
    async def start(request: Request):
        body = await read_json(request)
        if not isinstance(body.get("task"), str) or not body["task"].strip():
            return JSONResponse({"error": "Describe the assessment in the task field."}, status_code=400)
        wf = await workflow()
        who = getattr(request.state, "principal", None)
        if body.get("demo_fault") is not None and who is not None and not who.can("fault.inject"):
            return JSONResponse({"error": "Your role does not allow fault injection."}, status_code=403)
        kw = {"demo_fault": body.get("demo_fault"), "seed": body.get("seed"),
              "organisation_id": who.org if who else None, "prepared_by": who.sub if who else None}
        docs = body.get("documents") or []
        try:
            if request.query_params.get("stream") in ("1", "true"):
                from .api.sse import workflow_events

                def events():
                    return workflow_events(wf.stream(body["task"], docs, **kw))
                return StreamingResponse(events(), media_type="text/event-stream",
                                         headers={"cache-control": "no-store", "x-accel-buffering": "no"})
            return JSONResponse(await wf.start(body["task"], docs, **kw), status_code=201)
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)

    @needs_langgraph("case.read")
    async def status(request: Request):
        st = await owned_status(request)
        return JSONResponse(st) if st is not None else JSONResponse(not_found, status_code=404)

    @needs_langgraph("case.read")
    async def history(request: Request):
        if await owned_status(request) is None:
            return JSONResponse(not_found, status_code=404)
        return JSONResponse(await (await workflow()).history(request.path_params["tid"]))

    @needs_langgraph("case.read")  # the reviewer role is checked below
    async def review(request: Request):
        if await owned_status(request) is None:
            return JSONResponse(not_found, status_code=404)
        body = await read_json(request)
        p = getattr(request.state, "principal", None)
        if p is not None and p.authenticated:  # demo/oidc: the identity comes only from the verified token
            if not (p.can("report.standalone_approve") or p.can("report.release")):
                return JSONResponse({"error": "Your role cannot review assessments."}, status_code=403)
            who, reviewer_id = p.name, p.sub
        else:
            who, reviewer_id = reviewer_identity(request), None
            if (settings.is_production or settings.reviewer_tokens) and not who:
                return JSONResponse({"error": "Review needs an authenticated reviewer (X-Reviewer-Token)."},
                                    status_code=401)
        reviewer = who or str(body.get("reviewer") or "").strip()
        if not reviewer:
            return JSONResponse({"error": "Enter the reviewer's name."}, status_code=400)
        answer = {"action": body.get("action"), "reviewer": reviewer, "authenticated": bool(who),
                  "reviewer_id": reviewer_id, "acknowledged": list(body.get("acknowledged") or []),
                  "reason": body.get("reason"), "acknowledge_not_validated": body.get("acknowledge_not_validated") is True}
        try:
            return JSONResponse(await (await workflow()).resume(request.path_params["tid"], answer))
        except LookupError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)

    @needs_langgraph("case.prepare")
    async def cancel(request: Request):
        if await owned_status(request) is None:
            return JSONResponse(not_found, status_code=404)
        (await workflow()).cancel(request.path_params["tid"])
        return JSONResponse({"thread_id": request.path_params["tid"], "cancel_requested": True}, status_code=202)

    @needs_langgraph("case.prepare")
    async def recover(request: Request):
        if await owned_status(request) is None:
            return JSONResponse(not_found, status_code=404)
        return JSONResponse(await (await workflow()).recover(request.path_params["tid"]))

    async def shutdown():
        if holder["stack"] is not None:
            await holder["stack"].aclose()

    routes = [
        Route("/api/v2/cases", start, methods=["POST"]),
        Route("/api/v2/cases/{tid}", status, methods=["GET"]),
        Route("/api/v2/cases/{tid}/history", history, methods=["GET"]),
        Route("/api/v2/cases/{tid}/review", review, methods=["POST"]),
        Route("/api/v2/cases/{tid}/cancel", cancel, methods=["POST"]),
        Route("/api/v2/cases/{tid}/recover", recover, methods=["POST"]),
    ]
    return routes, shutdown
