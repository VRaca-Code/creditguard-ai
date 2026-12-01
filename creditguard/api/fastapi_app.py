"""The FastAPI application: typed routes, dependency injection, authentication and RBAC, OpenAPI, asynchronous
workflow execution, structured errors and server-sent events.

Migration is incremental. FastAPI serves the routes below natively (typed models, OpenAPI at /docs and
/openapi.json). Every other existing route, including Interface A ``/uaas/invoke`` for future independent
evaluation, is served unchanged by the mounted Starlette application, so no client breaks.

Run:  uvicorn --factory creditguard.api.fastapi_app:create_app

IMPLEMENTED BUT UNVERIFIED in the build environment (FastAPI could not be installed). The schemas, security,
use cases, error mapping and SSE framing it is built from are unit-tested (tests/unit/test_api_layer.py).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse

from ..config import Settings
from ..persistence.portfolio_quotas import PortfolioQuotaExceeded
from . import schemas, usecases
from .errors import error_body, map_exception, validation_details
from .security import Forbidden, Unauthenticated, authorise, principal_from_header
from .sse import frame, workflow_events

API_DESCRIPTION = (
    "CreditGuard AI: intelligent corporate credit underwriting. Reports are non-binding decision support for a "
    "human underwriter. Independent validation: Not performed (UAAS integration is deferred by design).")


def create_app(settings: Settings | None = None):
    """The ASGI application: FastAPI (with the existing app mounted), wrapped once in the request controls.
    ``.fastapi`` is the FastAPI instance (OpenAPI, routes)."""
    from ..app import create_app as create_starlette_app
    from ..security.identity import build_identity

    settings = settings or Settings.from_env()
    settings.validate()
    controlled = create_starlette_app(settings)  # existing routes, Interface A, static frontend
    legacy = controlled.app  # the router inside its request controls; the controls are re-applied around FastAPI
    service = legacy.state.service
    verifier, _ = build_identity(settings)
    identity_enabled = verifier is not None

    app = FastAPI(title="CreditGuard AI", version="2.0.0", description=API_DESCRIPTION,
                  openapi_tags=[{"name": "assessments"}, {"name": "reports"}, {"name": "review"},
                                {"name": "evidence"}, {"name": "workflows"}, {"name": "identity"}])
    app.state.settings, app.state.service = settings, service

    # -- dependency injection ---------------------------------------------------------------------------------
    def current_principal(request: Request, authorization: Annotated[str | None, Header()] = None):
        principal = principal_from_header(settings, verifier, authorization)
        if principal is not None:
            request.state.principal_sub = principal.sub
        return principal

    def require(permission: str | None = None):
        def dep(principal=Depends(current_principal)):
            return authorise(principal, permission, oidc=identity_enabled)
        return dep

    def org_scope(principal=Depends(require())):
        return usecases.scope(principal, identity_enabled)

    # -- structured errors ------------------------------------------------------------------------------------
    def cid(request: Request) -> str | None:
        return (request.scope.get("state") or {}).get("correlation_id") or request.headers.get("x-correlation-id")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return JSONResponse(error_body("The request is not valid.", "validation_error", cid(request),
                                       validation_details(exc.errors())), status_code=422)

    @app.exception_handler(PortfolioQuotaExceeded)
    @app.exception_handler(KeyError)
    @app.exception_handler(Unauthenticated)
    @app.exception_handler(Forbidden)
    @app.exception_handler(Exception)
    async def failed(request: Request, exc: Exception):
        status, code, msg = map_exception(exc)
        return JSONResponse(error_body(msg, code, cid(request)), status_code=status)

    errs = {401: {"model": schemas.ErrorOut}, 403: {"model": schemas.ErrorOut}, 404: {"model": schemas.ErrorOut},
            409: {"model": schemas.ErrorOut}, 422: {"model": schemas.ErrorOut}}

    # -- identity -----------------------------------------------------------------------------------------------
    @app.get("/api/v2/me", response_model=schemas.MeOut, tags=["identity"], responses=errs)
    async def me(principal=Depends(require())):
        return usecases.me(principal)

    # -- assessments and reports (typed v2 routes; v1 stays on the mounted app) --------------------------------
    @app.post("/api/v2/assessments", response_model=schemas.AssessmentOut, tags=["assessments"], responses=errs)
    async def assess(body: schemas.AssessmentIn, principal=Depends(require("case.prepare"))):
        return await run_in_threadpool(usecases.assess, service, principal, body)  # long-running, off the loop

    @app.get("/api/v2/reports", response_model=list[schemas.ReportSummaryOut], tags=["reports"], responses=errs)
    async def reports(org=Depends(org_scope), _p=Depends(require("report.read")),
                      limit: Annotated[int, Query(ge=1, le=500)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
                      state: schemas.ReportState | None = None, case_id: str | None = None):
        return await run_in_threadpool(usecases.list_reports, service, org, limit=limit, offset=offset, state=state,
                                       case_id=case_id)

    @app.get("/api/v2/reports/{report_id}", tags=["reports"], responses=errs)
    async def report(report_id: str, org=Depends(org_scope), _p=Depends(require("report.read"))):
        return await run_in_threadpool(usecases.get_report, service, org, report_id)

    @app.post("/api/v2/reports/{report_id}/notes", tags=["review"], responses=errs)
    async def note(report_id: str, body: schemas.NoteIn, org=Depends(org_scope),
                   principal=Depends(require("report.commentary"))):
        return await run_in_threadpool(usecases.add_note, service, principal, org, report_id, body)

    @app.post("/api/v2/reports/{report_id}/standalone-approval", tags=["review"], responses=errs)
    async def standalone_approval(report_id: str, body: schemas.StandaloneApprovalIn, org=Depends(org_scope),
                                  principal=Depends(require("report.standalone_approve"))):
        return await run_in_threadpool(usecases.approve_standalone, service, principal, org, report_id, body,
                                       identity_enabled)

    @app.get("/api/v2/evidence-exports/{report_id}", tags=["evidence"], responses=errs)
    async def evidence(report_id: str, org=Depends(org_scope), principal=Depends(require("evidence.export"))):
        body = await run_in_threadpool(usecases.evidence_export, service, principal, org, report_id)
        return JSONResponse(body, headers={"x-creditguard-document-type": "execution-evidence; not-a-validation-report"})

    @app.post("/api/v2/evidence/search", response_model=schemas.EvidenceSearchOut, tags=["evidence"], responses=errs)
    async def search(body: schemas.EvidenceSearchIn, principal=Depends(require("report.read"))):
        return await run_in_threadpool(usecases.evidence_search, service, principal, body)

    # -- LangGraph case workflows: start, live stream, inspect, review, cancel, recover ------------------------
    _wf: dict = {}

    async def workflow():
        if "wf" not in _wf:
            from ..orchestration.case_workflow import CaseWorkflow
            from ..orchestration.checkpointing import open_checkpointer

            cm = open_checkpointer(settings)
            _wf["cm"], _wf["wf"] = cm, CaseWorkflow(service, await cm.__aenter__())
        return _wf["wf"]

    @app.on_event("shutdown")
    async def close_checkpointer():
        if "cm" in _wf:
            await _wf["cm"].__aexit__(None, None, None)

    async def owned_case(thread_id, principal):
        """Check ownership before reading or mutating a workflow."""
        wf = await workflow()
        try:
            state = await wf.status(thread_id)
        except KeyError:
            raise KeyError("No case workflow with that id.") from None
        if identity_enabled and state.get("organisation_id") != principal.org:
            raise KeyError("No case workflow with that id.")
        return wf, state

    @app.post("/api/v2/cases", tags=["workflows"], responses=errs)
    async def start_case(body: schemas.CaseStartIn, principal=Depends(require("case.prepare")),
                         stream: bool = False):
        kw = usecases.case_kwargs(principal, body)
        wf = await workflow()
        docs = [d.model_dump() for d in body.documents]
        if stream:
            prepared = wf.prepare_execution(body.task, docs, **kw)
            return StreamingResponse(workflow_events(wf.stream_prepared(prepared)), media_type="text/event-stream",
                                     headers={"cache-control": "no-store", "x-accel-buffering": "no"})
        return await wf.start(body.task, docs, **kw)

    @app.get("/api/v2/cases/{thread_id}", tags=["workflows"], responses=errs)
    async def case_status(thread_id: str, _p=Depends(require("report.read"))):
        _, state = await owned_case(thread_id, _p)
        return state

    @app.get("/api/v2/cases/{thread_id}/history", tags=["workflows"], responses=errs)
    async def case_history(thread_id: str, _p=Depends(require("report.read"))):
        wf, _ = await owned_case(thread_id, _p)
        return await wf.history(thread_id)

    @app.post("/api/v2/cases/{thread_id}/review", tags=["workflows"], responses=errs)
    async def case_review(thread_id: str, body: schemas.CaseReviewIn,
                          principal=Depends(require("report.standalone_approve"))):
        wf, _ = await owned_case(thread_id, principal)
        return await wf.resume(thread_id, usecases.review_answer(principal, body))

    @app.post("/api/v2/cases/{thread_id}/cancel", tags=["workflows"], responses=errs)
    async def case_cancel(thread_id: str, _p=Depends(require("case.prepare"))):
        wf, _ = await owned_case(thread_id, _p)
        wf.cancel(thread_id)
        return await wf.status(thread_id)

    @app.post("/api/v2/cases/{thread_id}/recover", tags=["workflows"], responses=errs)
    async def case_recover(thread_id: str, _p=Depends(require("case.prepare"))):
        wf, _ = await owned_case(thread_id, _p)
        return await wf.recover(thread_id)

    @app.get("/api/v2/cases/{thread_id}/events", tags=["workflows"], responses=errs)
    async def case_events(thread_id: str, _p=Depends(require("report.read"))):
        """A one-shot status event for clients that reconnect to a running thread (the live stream is POST
        /api/v2/cases?stream=true)."""
        _, st = await owned_case(thread_id, _p)
        return StreamingResponse(iter([frame({"type": "status", **st}, event="status", id=1)]),
                                 media_type="text/event-stream")

    # everything else: the existing application, unchanged (v1 routes, /uaas/invoke, /oidc, static frontend)
    app.mount("/", legacy)
    from ..security.controls import RequestControls

    from ..security.portfolio import PortfolioRoutes

    controlled = PortfolioRoutes(app) if settings.portfolio_mode else app
    wrapped = RequestControls(controlled, max_bytes=settings.max_request_bytes, per_minute=settings.rate_limit_per_minute,
                              metrics=legacy.state.metrics, router=legacy)
    wrapped.state, wrapped.fastapi = app.state, app
    return wrapped
