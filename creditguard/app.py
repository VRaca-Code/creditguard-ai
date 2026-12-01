"""ASGI application: API gateway, UAAS test endpoint, and the review frontend.

Run:  uvicorn --factory creditguard.app:create_app --host 0.0.0.0 --port 8000
A configuration error (for example VALIDATOR_MODE=mock with APP_ENV=production)
stops the process at startup. The frontend is served from /app (built into
creditguard/static/app by frontend/build.sh).
"""
from __future__ import annotations

import hmac
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .config import Settings
from .demo_data import SCENARIOS
from .faults import FaultSpecError
from .ingest import MAX_BYTES, IngestError, extract
from .llm import LLMError
from .interface_a import make_invoke_endpoint
from .service import ReviewError, UnderwritingService
from .trace import AGENT_IDS
from .workflow import execution_mode, orchestrator_name

STATIC = Path(__file__).resolve().parent / "static" / "app"


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or Settings.from_env()
    settings.validate()  # refuses to start on illegal combinations (e.g. mock validator in production)
    service = UnderwritingService(settings)

    from .security.controls import Metrics, RequestControls
    from .security.identity import PERMISSIONS, ROLES, AuthError, Principal, build_identity

    verifier, demo_issuer = build_identity(settings)
    metrics = Metrics()
    identity_mode = settings.auth_mode

    def principal_of(request: Request) -> Principal | None:
        """The verified caller. In demo/oidc mode only a valid signed token counts (shared with FastAPI)."""
        from .api.security import principal_from_header

        return principal_from_header(settings, verifier, request.headers.get("authorization"))

    def guard(fn=None, *, permission: str | None = None):
        """Authentication on every guarded route; ``permission`` adds role-based authorisation."""
        def deco(f):
            async def wrapper(request: Request):
                who = principal_of(request)
                if who is None:
                    msg = ("Sign in: send a valid identity token." if verifier is not None
                           else "Sign in with the CreditGuard API token.")
                    return JSONResponse({"error": msg}, status_code=401)
                if permission and not who.can(permission):
                    return JSONResponse({"error": f"Your role does not allow this ({permission})."}, status_code=403)
                request.state.principal = who
                request.scope.setdefault("state", {})["principal_sub"] = who.sub
                return await f(request)
            wrapper.__name__ = getattr(f, "__name__", "endpoint")
            return wrapper
        return deco(fn) if fn is not None else deco

    def org_of(request: Request) -> str | None:
        """The organisation filter: the caller's organisation in demo/oidc mode; none in legacy mode."""
        return request.state.principal.org if verifier is not None else None

    async def _json(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = None
        return body if isinstance(body, dict) else {}

    async def health(request: Request):
        return JSONResponse({"status": "ok", "app_env": settings.app_env, "validator_mode": settings.validator_mode,
                             "uaas_test_endpoint": settings.uaas_test_endpoint,
                             "llm_provider": settings.llm_provider})

    async def ready(request: Request):
        """Readiness: the database answers, the identity verifier has keys, the frontend is built."""
        checks = {}
        try:
            service.db.execute("SELECT 1").fetchone()
            checks["database"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["database"] = f"error: {type(exc).__name__}"
        checks["identity"] = ("legacy" if verifier is None else
                              "ok" if (verifier.jwks_url or verifier._keys) else "error: no signing keys")
        checks["frontend"] = "ok" if STATIC.is_dir() else "not built"
        ok = checks["database"] == "ok" and not checks["identity"].startswith("error")
        return JSONResponse({"ready": ok, "checks": checks}, status_code=200 if ok else 503)

    async def metrics_endpoint(request: Request):
        from starlette.responses import PlainTextResponse

        if settings.is_production and not principal_of(request):
            return JSONResponse({"error": "Sign in."}, status_code=401)
        return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")

    @guard
    async def config(request: Request):
        return JSONResponse({
            "app_env": settings.app_env, "validator_mode": settings.validator_mode,
            "llm_provider": settings.llm_provider, "llm_model": settings.llm_model,
            "max_agent_retries": settings.max_agent_retries,
            "fault_injection_allowed": settings.fault_injection_allowed, "agents": list(AGENT_IDS),
            "auth_required": bool(settings.api_token) or verifier is not None,
            "auth_mode": identity_mode,
            "reviewer_auth_required": settings.is_production or bool(settings.reviewer_tokens),
            "execution_mode": execution_mode(settings), "orchestrator": orchestrator_name(settings),
            "case_workflow_available": orchestrator_name(settings) == "langgraph",
            "checkpointer": settings.checkpointer,
            "text_editing": False,
            "independent_validation": "NOT_PERFORMED" if settings.validator_mode != "real" else "CONFIGURED",
            "product_subtitle": "Intelligent Corporate Credit Underwriting Platform",
            "observability": __import__("creditguard.observability", fromlist=["x"]).langsmith_status(),
            "database": "postgresql" if service.db.dialect == "postgresql" else "sqlite",
        })

    @guard
    async def demo_scenarios(request: Request):
        return JSONResponse([
            {"scenario_id": s["scenario_id"], "title": s["title"], "scenario_class": s["scenario_class"],
             "task": s["task"], "documents": [{"id": d["id"], "text": d["text"]} for d in s["documents"]]}
            for s in SCENARIOS
        ])

    @guard(permission="case.prepare")
    async def assess(request: Request):
        body = await _json(request)
        who = request.state.principal
        if not isinstance(body.get("task"), str) or not body["task"].strip():
            return JSONResponse({"error": "Describe the assessment in the task field."}, status_code=400)
        if body.get("demo_fault") is not None and not who.can("fault.inject"):
            return JSONResponse({"error": "Your role does not allow fault injection."}, status_code=403)
        try:
            out = await run_in_threadpool(  # long-running: does not block other requests
                service.assess, body["task"], body.get("documents") or [], demo_fault=body.get("demo_fault"),
                seed=body.get("seed"), organisation_id=who.org, prepared_by=who.sub)
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except LLMError as exc:
            return JSONResponse({"error": f"The language model could not be reached: {exc}"}, status_code=exc.status)
        except (ValueError, FaultSpecError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse(out)

    def _int(request, name, default, lo, hi):
        try:
            return max(lo, min(hi, int(request.query_params.get(name, default))))
        except ValueError:
            return default

    @guard(permission="report.read")
    async def list_reports(request: Request):
        q = request.query_params
        rows = service.list(limit=_int(request, "limit", 100, 1, 500), offset=_int(request, "offset", 0, 0, 10**6),
                            org=org_of(request), state=q.get("state") or None, case_id=q.get("case_id") or None)
        return JSONResponse([summary(r) for r in rows])

    @guard(permission="report.read")
    async def get_report(request: Request):
        r = service.get(request.path_params["rid"], org=org_of(request))
        return JSONResponse(r) if r else JSONResponse({"error": "No report with that id."}, status_code=404)

    @guard(permission="report.read")
    async def tool_executions(request: Request):
        """Every recorded tool request of a report version, blocked ones included, with its validator finding."""
        r = service.get(request.path_params["rid"], org=org_of(request))
        if not r:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        raw = (r.get("validation") or {}).get("raw") or {}
        found = {}
        for f in raw.get("findings") or [] if isinstance(raw, dict) else []:
            subj = f.get("subject") if isinstance(f, dict) else None
            if isinstance(subj, dict) and isinstance(subj.get("tool_execution_id"), str):
                found[subj["tool_execution_id"]] = {k: f.get(k) for k in ("finding_id", "status", "check", "observed")}
        recs = (r.get("package") or {}).get("tool_executions") or []
        return JSONResponse({"report_id": r["report_id"], "count": len(recs),
                             "executions": [{**x, "finding": found.get(x.get("execution_id"))} for x in recs]})

    @guard(permission="report.read")
    async def run_versions(request: Request):
        org = org_of(request)
        return JSONResponse([v for v in service.run_versions(request.path_params["run_id"])
                             if org is None or v.get("organisation_id") == org])

    @guard
    async def edit_report(request: Request):
        # Phase 2.1: the validated report text cannot be edited; commentary is kept apart
        try:
            service.edit_text(request.path_params["rid"], "")
        except KeyError:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        except ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)

    def reviewer_identity(request: Request) -> str | None:
        """Legacy mode: the reviewer token header. Demo/oidc mode: the verified caller's name."""
        if verifier is not None:
            who = getattr(request.state, "principal", None) or principal_of(request)
            return who.name if who else None
        tok = request.headers.get("x-reviewer-token", "")
        for known, who in settings.reviewer_tokens.items():
            if tok and hmac.compare_digest(tok, known):
                return who
        return None

    @guard(permission="report.commentary")
    async def add_commentary(request: Request):
        body = await _json(request)
        if service.get(request.path_params["rid"], org=org_of(request)) is None:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        who = reviewer_identity(request)
        author = who or str(body.get("author", "")).strip()
        if settings.reviewer_tokens and not who:
            return JSONResponse({"error": "Commentary needs an authenticated reviewer."}, status_code=403)
        try:
            return JSONResponse(service.add_commentary(request.path_params["rid"], author, str(body.get("text", "")),
                                                       authenticated=bool(who),
                                                       kind=str(body.get("kind") or "comment")))
        except KeyError:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        except ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @guard(permission="report.revalidate")
    async def revalidate(request: Request):
        if service.get(request.path_params["rid"], org=org_of(request)) is None:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        try:
            return JSONResponse(await run_in_threadpool(service.revalidate, request.path_params["rid"]))
        except KeyError:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        except ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)

    @guard(permission="report.release")
    async def release(request: Request):
        body = await _json(request)
        if verifier is not None:  # the reviewer is the verified caller; any name in the body is ignored
            p = request.state.principal
            who, reviewer_id, org = p.name, p.sub, p.org
        else:
            who, reviewer_id, org = reviewer_identity(request), None, None
        if not who and not str(body.get("reviewer", "")).strip():
            return JSONResponse({"error": "Enter the reviewer's name before releasing."}, status_code=400)
        try:
            r = service.approve_and_release(request.path_params["rid"], who or body["reviewer"].strip(),
                                            list(body.get("acknowledged", [])), authenticated=bool(who),
                                            reviewer_id=reviewer_id, org=org)
        except KeyError:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        except ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        return JSONResponse(r)

    @guard(permission="report.standalone_approve")
    async def standalone_approve(request: Request):
        """Approve as human-reviewed decision support that has NOT been independently validated. Separate from
        /release: it never releases a report and never confers a verified designation."""
        body = await _json(request)
        if verifier is not None:
            p = request.state.principal
            who, reviewer_id, org = p.name, p.sub, p.org
        else:
            who, reviewer_id, org = reviewer_identity(request), None, None
        if not who and not str(body.get("reviewer", "")).strip():
            return JSONResponse({"error": "Enter the reviewer's name before approving."}, status_code=400)
        try:
            r = service.approve_standalone(request.path_params["rid"], who or body["reviewer"].strip(),
                                           acknowledge_not_validated=body.get("acknowledge_not_validated") is True,
                                           authenticated=bool(who), reviewer_id=reviewer_id, org=org,
                                           note=str(body.get("note") or ""))
        except KeyError:
            return JSONResponse({"error": "No report with that id."}, status_code=404)
        except ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        return JSONResponse(r)

    @guard(permission="document.upload")
    async def extract_documents(request: Request):
        """Multipart upload (field 'files'): PDF, .docx, .txt, .md, .csv -> case documents with a preview of
        what the agents will be able to read. Nothing is stored; the client sends the text with the assessment."""
        if "multipart/form-data" not in request.headers.get("content-type", ""):
            return JSONResponse({"error": "Upload files as multipart/form-data in the field 'files'."}, status_code=415)
        try:
            form = await request.form(max_files=20, max_part_size=MAX_BYTES + 1024)
        except Exception as exc:
            return JSONResponse({"error": f"The upload could not be read: {exc}"}, status_code=400)
        docs, errors, used = [], [], set(filter(None, request.query_params.get("existing", "").split(",")))
        for f in form.getlist("files"):
            if not hasattr(f, "read"):
                continue
            data = await f.read()
            try:
                ex = await run_in_threadpool(extract, f.filename or "document", data)
            except IngestError as exc:
                errors.append({"filename": f.filename, "error": str(exc)})
                continue
            base, n = ex.id, 2
            while ex.id in used:
                ex.id, n = f"{base}-{n}", n + 1
            used.add(ex.id)
            docs.append(ex.preview())
        await form.close()
        return JSONResponse({"documents": docs, "errors": errors})

    # -- trusted credit policy administration (spec 6.4) --------------------------------------
    from .policies import PolicyError, PolicyRegistry

    registry = PolicyRegistry(settings.db_path)

    def policy_admin(request: Request, permission: str = "policy.register") -> str | None:
        if verifier is not None:
            p = principal_of(request)
            if p is not None and p.can(permission):
                request.state.principal = p
                return p.sub
            return None
        auth = request.headers.get("authorization", "")
        tok = auth[7:] if auth.lower().startswith("bearer ") else ""
        for known, who in settings.policy_admin_tokens.items():
            if tok and hmac.compare_digest(tok, known):
                return who
        return None

    def _policy_json(p):
        d = p.model_dump(mode="json")
        d.pop("text", None)
        return d

    def policy_org(request: Request) -> str:
        p = getattr(request.state, "principal", None)
        return p.org if (verifier is not None and p is not None) else settings.organisation_id

    @guard(permission="policy.read")
    async def list_policies(request: Request):
        return JSONResponse([_policy_json(p) for p in registry.list(policy_org(request))])

    async def register_policy(request: Request):
        who = policy_admin(request)
        if not who:
            return JSONResponse({"error": "Only a policy administrator can register a policy."}, status_code=403)
        body = await _json(request)
        try:
            import datetime as dt

            rec = registry.register(
                organisation_id=policy_org(request), policy_id=body["policy_id"], version=str(body["version"]),
                name=body["name"], text=body["text"], effective_from=dt.date.fromisoformat(body["effective_from"]),
                effective_to=dt.date.fromisoformat(body["effective_to"]) if body.get("effective_to") else None,
                actor=who, provenance=body.get("provenance", f"registered via API by {who}"))
        except (KeyError, ValueError, PolicyError) as exc:
            return JSONResponse({"error": f"The policy was not registered: {exc}"}, status_code=400)
        return JSONResponse(_policy_json(rec), status_code=201)

    async def approve_policy(request: Request):
        who = policy_admin(request, "policy.approve")
        if not who:
            return JSONResponse({"error": "Only a policy administrator can approve a policy."}, status_code=403)
        try:
            rec = registry.approve(policy_org(request), request.path_params["policy_id"],
                                   request.path_params["version"], who)
        except PolicyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        return JSONResponse(_policy_json(rec))

    async def root(request: Request):
        return RedirectResponse("/app/")

    routes = [
        Route("/", root),
        Route("/healthz", health),
        Route("/health", health),
        Route("/ready", ready),
        Route("/metrics", metrics_endpoint),
        Route("/uaas/invoke", make_invoke_endpoint(settings), methods=["POST"]),
        Route("/api/v1/config", config),
        Route("/api/v1/demo/scenarios", demo_scenarios),
        Route("/api/v1/assessments", assess, methods=["POST"]),
        Route("/api/v1/documents/extract", extract_documents, methods=["POST"]),
        Route("/api/v1/reports", list_reports),
        Route("/api/v1/reports/{rid}", get_report, methods=["GET"]),
        Route("/api/v1/reports/{rid}", edit_report, methods=["PATCH"]),
        Route("/api/v1/reports/{rid}/tool-executions", tool_executions, methods=["GET"]),
        Route("/api/v1/reports/{rid}/revalidate", revalidate, methods=["POST"]),
        Route("/api/v1/reports/{rid}/release", release, methods=["POST"]),
        Route("/api/v1/reports/{rid}/standalone-approval", standalone_approve, methods=["POST"]),
        Route("/api/v1/reports/{rid}/commentary", add_commentary, methods=["POST"]),
        Route("/api/v1/runs/{run_id}", run_versions),
        Route("/api/v1/policies", list_policies, methods=["GET"]),
        Route("/api/v1/policies", register_policy, methods=["POST"]),
        Route("/api/v1/policies/{policy_id}/{version}/approve", approve_policy, methods=["POST"]),
    ]
    from .api_cases import case_routes
    from .api_extra import extra_routes

    routes += extra_routes(settings, service, guard, org_of, metrics, verifier, demo_issuer)

    v2, v2_shutdown = case_routes(settings, service, guard, reviewer_identity, _json)
    routes += v2
    if STATIC.is_dir():
        routes.append(Mount("/app", app=StaticFiles(directory=STATIC, html=True), name="app"))
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await v2_shutdown()  # closes the LangGraph checkpointer

    inner = Starlette(routes=routes, lifespan=lifespan)
    inner.state.service = service
    inner.state.settings = settings
    inner.state.metrics = metrics
    # request controls wrap everything: correlation ids, logs, security headers, size limit, rate limit, metrics
    from .security.portfolio import PortfolioRoutes

    controlled = PortfolioRoutes(inner) if settings.portfolio_mode else inner
    app = RequestControls(controlled, max_bytes=settings.max_request_bytes, per_minute=settings.rate_limit_per_minute,
                          metrics=metrics, router=inner)
    app.state = inner.state
    return app


def summary(r: dict) -> dict:
    dec = r["decision"]
    return {
        "report_id": r["report_id"], "case_id": r["case_id"], "run_id": r["run_id"], "version": r["version"],
        "created": r["created"], "validator_mode": r["validation"]["mode"], "uaas_status": dec["uaas_status"],
        "internal_status": dec["internal_status"], "action": dec["action"], "gaps": dec["gaps"],
        "verification_valid": r["verification_valid"], "superseded_by": r["superseded_by"],
        "released": bool(r["released"]), "state": r.get("state"),
        "independent_validation": "PERFORMED" if (r["validation"]["mode"] == "real" and r["verification_valid"])
        else "NOT_PERFORMED",
        "standalone_approved": r.get("state") == "STANDALONE_APPROVED", "first_line": r["text"].splitlines()[0] if r["text"] else "",
        "conclusion": next((ln[11:].strip() for ln in reversed(r["text"].splitlines())
                            if ln.startswith("Conclusion:")), None),
    }
