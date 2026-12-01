"""API v1 additions (Phase 4): identity, dashboard, audit, export, evaluations, stress tests, validator status and
workflow topology. Every route is authenticated and scoped to the caller's organisation in demo/oidc mode.

    GET  /oidc/.well-known/openid-configuration   demo issuer only (AUTH_MODE=demo)
    GET  /oidc/jwks.json                          demo issuer only
    GET  /oidc/users                              the synthetic demo users (no secrets)
    POST /oidc/token        {"user": "u-reviewer"}  demo issuer only; signs an RS256 token
    GET  /api/v1/me
    GET  /api/v1/dashboard
    GET  /api/v1/audit?case_id=&type=&limit=&offset=
    GET  /api/v1/reports/{rid}/export.json | export.pdf
    GET  /api/v1/reports/{rid}/validation/raw     needs validation.raw
    GET  /api/v1/evaluations                      measured results, mock and real kept apart
    POST /api/v1/evaluations/run                  administrator; the labelled mock only
    GET  /api/v1/stress-tests/defaults
    POST /api/v1/stress-tests  {"report_id": ..., "scenarios": [...]?}
    GET  /api/v1/validation/status
    GET  /api/v1/workflow/topology
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "evaluation" / "results"
# stress baseline field -> the report's claim field (the claims carry the observed, cited values)
STRESS_FIELDS = {"cfads": "cfads", "total_debt_service": "total_debt_service", "revenue": "revenue",
                 "ebitda": "ebitda", "ebit": "ebit", "interest_expense": "interest_expense", "total_debt": "total_debt"}


def extra_routes(settings, service, guard, org_of, metrics, verifier, demo_issuer):
    def not_found():
        return JSONResponse({"error": "No report with that id."}, status_code=404)

    async def body_of(request):
        try:
            b = await request.json()
        except Exception:  # noqa: BLE001
            return {}
        return b if isinstance(b, dict) else {}

    # -- identity ----------------------------------------------------------------------------------------------
    async def oidc_discovery(request):
        return JSONResponse(demo_issuer.discovery()) if demo_issuer else JSONResponse({}, status_code=404)

    async def oidc_jwks(request):
        return JSONResponse(demo_issuer.jwks) if demo_issuer else JSONResponse({}, status_code=404)

    async def oidc_users(request):
        if not demo_issuer:
            return JSONResponse({}, status_code=404)
        from .security.identity import DEMO_USERS

        return JSONResponse([{"sub": k, "name": n, "org": o, "roles": r} for k, (n, o, r) in DEMO_USERS.items()
                             if not settings.portfolio_mode or k in {"u-analyst", "u-auditor"}])

    async def oidc_token(request):
        """Demo sign-in. A real deployment uses its identity provider; this route does not exist there."""
        if not demo_issuer or settings.is_production:
            return JSONResponse({}, status_code=404)
        b = await body_of(request)
        if settings.portfolio_mode:
            if b.get("user") not in ("u-analyst", "u-auditor"):
                return JSONResponse(
                    {"error": "Identity unavailable in portfolio mode"},
                    status_code=403,
                )

        from .security.identity import AuthError

        try:
            tok = demo_issuer.issue(str(b.get("user", "")))
        except AuthError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"access_token": tok, "token_type": "Bearer", "expires_in": demo_issuer.ttl_s})

    @guard
    async def me(request):
        return JSONResponse(request.state.principal.public())

    # -- dashboard ---------------------------------------------------------------------------------------------
    @guard(permission="report.read")
    async def dashboard(request):
        rows = await run_in_threadpool(service.list, 500, org_of(request))
        by_state, by_status, by_mode, critical, durations = {}, {}, {}, 0, []
        coverage_req = coverage_cov = 0
        cases = set()
        from .enforcement import manifest_gaps

        for r in rows:
            cases.add(r["case_id"])
            by_state[r["state"]] = by_state.get(r["state"], 0) + 1
            d = r["decision"] or {}
            by_status[d.get("internal_status")] = by_status.get(d.get("internal_status"), 0) + 1
            mode = (r["validation"] or {}).get("mode")
            by_mode[mode] = by_mode.get(mode, 0) + 1
            raw = (r["validation"] or {}).get("raw")
            if isinstance(raw, dict):
                critical += sum(1 for f in raw.get("findings") or [] if isinstance(f, dict)
                                and f.get("status") in ("FAIL", "BLOCK") and f.get("severity") in ("critical", "high"))
                man = (r["package"] or {}).get("validation_manifest") or {}
                req = len(man.get("required") or [])
                gaps = manifest_gaps(man, raw.get("findings") or []) if req else None
                if gaps is not None:
                    coverage_req += req
                    coverage_cov += req - len(gaps)
            hist = r.get("state_history") or []
            if len(hist) > 1:
                durations.append(hist[-1]["at"] - hist[0]["at"])
        recent = [{"report_id": r["report_id"], "case_id": r["case_id"], "version": r["version"],
                   "state": r["state"], "status": (r["decision"] or {}).get("internal_status"),
                   "validator_mode": (r["validation"] or {}).get("mode"), "created": r["created"]} for r in rows[:10]]
        return JSONResponse({
            "reports": len(rows), "cases": len(cases), "by_state": by_state, "by_status": by_status,
            "by_validator_mode": by_mode, "critical_findings": critical,
            "awaiting_review": by_state.get("AWAITING_HUMAN_REVIEW", 0), "released": by_state.get("RELEASED", 0),
            "standalone_review": by_state.get("STANDALONE_REVIEW", 0),
            "standalone_approved": by_state.get("STANDALONE_APPROVED", 0),
            "independently_validated": sum(1 for r in rows if (r["validation"] or {}).get("mode") == "real"
                                           and r.get("verification_valid")),
            "blocked_or_failed": by_state.get("VALIDATION_FAILED", 0),
            "held": by_state.get("VALIDATION_UNAVAILABLE", 0) + by_state.get("VALIDATION_INCONCLUSIVE", 0),
            "validation_coverage": (coverage_cov / coverage_req) if coverage_req else None,
            "mean_lifecycle_seconds": (sum(durations) / len(durations)) if durations else None,
            "validator_mode": service.adapter.mode, "llm_provider": settings.llm_provider, "recent": recent})

    # -- audit and export ----------------------------------------------------------------------------------------
    @guard(permission="audit.read")
    async def audit(request):
        from .audit import trail

        q = request.query_params
        try:
            limit, offset = max(1, min(1000, int(q.get("limit", 200)))), max(0, int(q.get("offset", 0)))
        except ValueError:
            limit, offset = 200, 0
        rows = await run_in_threadpool(service.list, 500, org_of(request))
        return JSONResponse(trail(rows, case_id=q.get("case_id") or None, type_prefix=q.get("type") or None,
                                  limit=limit, offset=offset))

    @guard(permission="report.export")
    async def export_json(request):
        from .reports_export import export_json as ej

        r = service.get(request.path_params["rid"], org=org_of(request))
        if not r:
            return not_found()
        return Response(json.dumps(ej(r), indent=2, default=str), media_type="application/json", headers={
            "content-disposition": f'attachment; filename="{r["report_id"]}-v{r["version"]}.json"'})

    @guard(permission="report.export")
    async def export_pdf(request):
        from .reports_export import export_pdf as ep

        r = service.get(request.path_params["rid"], org=org_of(request))
        if not r:
            return not_found()
        data = await run_in_threadpool(ep, r)
        return Response(data, media_type="application/pdf", headers={
            "content-disposition": f'attachment; filename="{r["report_id"]}-v{r["version"]}.pdf"'})

    @guard(permission="validation.raw")
    async def raw_validation(request):
        r = service.get(request.path_params["rid"], org=org_of(request))
        if not r:
            return not_found()
        v = r.get("validation") or {}
        return JSONResponse({"report_id": r["report_id"], "version": r["version"], "mode": v.get("mode"),
                             "request_sha256": r.get("request_sha256"), "verified_sha256": r.get("verified_sha256"),
                             "verification_valid": r.get("verification_valid"), "raw": v.get("raw"),
                             "error": v.get("error")})

    # -- evaluations -------------------------------------------------------------------------------------------
    @guard(permission="evaluation.read")
    async def evaluations(request):
        out = {}
        for mode in ("mock", "real"):
            p = EVAL_DIR / f"{mode}-latest.json"
            out[mode] = json.loads(p.read_text()) if p.exists() else None
        return JSONResponse({"results": out, "note": "mock results are CreditGuard's labelled stand-in, not UAAS; "
                                                     "real results exist only after a run against UAAS"})

    @guard(permission="evaluation.run")
    async def run_eval(request):
        from .evaluation import run_evaluation, write_results

        result = await run_in_threadpool(run_evaluation)  # always the labelled mock from the API
        write_results(result, EVAL_DIR)
        return JSONResponse({k: result[k] for k in ("validator", "overall", "detection_rate", "missed",
                                                    "false_alarms", "errors")})

    # -- stress tests ------------------------------------------------------------------------------------------
    @guard(permission="stress.run")
    async def stress_defaults(request):
        from .finance.stress import DEFAULT_SCENARIOS

        return JSONResponse([s.model_dump(mode="json") for s in DEFAULT_SCENARIOS])

    @guard(permission="stress.run")
    async def stress(request):
        from pydantic import ValidationError

        from .finance.stress import Baseline, Scenario, Thresholds, run_scenarios

        b = await body_of(request)
        r = service.get(str(b.get("report_id", "")), org=org_of(request))
        if not r:
            return not_found()
        pkg = r["package"] or {}
        period = (pkg.get("report") or {}).get("structured", {}).get("period") or None
        claims = {c["field"]: c for c in pkg.get("claims") or [] if not period or c.get("period") == period}
        figs, evidence = {}, {}
        for k, field in STRESS_FIELDS.items():
            c = claims.get(field)
            if c:
                try:
                    figs[k] = Decimal(str(c["value"]))
                    evidence[k] = c["claim_id"]
                except InvalidOperation:
                    pass
        if "cfads" not in figs or "total_debt_service" not in figs:
            return JSONResponse({"error": "This report has no observed cash flow available for debt service and "
                                          "annual debt service, so it cannot be stress tested."}, status_code=422)
        currencies = {c.get("currency") for c in claims.values() if c.get("currency")}
        if len(currencies) > 1:
            return JSONResponse({"error": f"Mixed currencies {sorted(currencies)}; convert first."}, status_code=422)
        th = (pkg.get("policy") or {}).get("thresholds") or {}
        try:
            base = Baseline(currency=(currencies or {"unknown"}).pop(), period=period or "", evidence=evidence, **figs)
            scen = [Scenario(**s) for s in b["scenarios"]] if isinstance(b.get("scenarios"), list) else None
            thr = Thresholds(**{k: th[k] for k in ("dscr_min", "debt_to_ebitda_max", "interest_coverage_min")
                                if th.get(k) is not None})
        except (ValidationError, TypeError) as exc:
            return JSONResponse({"error": f"Invalid scenario: {exc}"}, status_code=400)
        out = run_scenarios(base, thr, scen)
        metrics.inc("stress_test.run")
        return JSONResponse({"report_id": r["report_id"], "version": r["version"], **out})

    # -- execution evidence export ------------------------------------------------------------------------------
    @guard(permission="evidence.export")
    async def evidence_export(request):
        from .evidence import build_evidence

        r = service.get(request.path_params["rid"], org=org_of(request))
        if not r:
            return not_found()
        versions = [v for v in service.run_versions(r["run_id"]) if v.get("organisation_id") == r.get("organisation_id")]
        p = getattr(request.state, "principal", None)
        body = build_evidence(r, versions, generated_by=p.sub if p else None)
        headers = {"x-creditguard-document-type": "execution-evidence; not-a-validation-report"}
        if request.query_params.get("download") == "1":
            headers["content-disposition"] = f'attachment; filename="{r["report_id"]}-v{r["version"]}-evidence.json"'
        return Response(json.dumps(body, indent=2, default=str), media_type="application/json", headers=headers)

    @guard(permission="report.read")
    async def evidence_search(request):
        """Keyword, semantic and hybrid retrieval over the caller's organisation's stored document chunks."""
        from pydantic import ValidationError

        from .api import schemas, usecases

        q = dict(request.query_params)
        try:
            body = schemas.EvidenceSearchIn(**{k: (int(v) if k == "k" else v) for k, v in q.items()})
        except (ValidationError, ValueError) as exc:
            return JSONResponse({"error": "Invalid search.", "details": str(exc)[:500]}, status_code=422)
        out = await run_in_threadpool(usecases.evidence_search, service, request.state.principal, body)
        return JSONResponse(out.model_dump())

    @guard(permission="evidence.export")
    async def evidence_index(request):
        org = org_of(request)
        rows = service.list(limit=200, org=org)
        return JSONResponse({"document_type": "EXECUTION_EVIDENCE_INDEX", "is_validation_report": False,
                             "exports": [{"report_id": x["report_id"], "case_id": x["case_id"],
                                          "version": x["version"], "state": x.get("state"),
                                          "href": f"/api/v1/evidence-exports/{x['report_id']}"} for x in rows]})

    # -- validator status and topology ---------------------------------------------------------------------------
    @guard
    async def validation_status(request):
        from urllib.parse import urlparse

        mode = service.adapter.mode
        u = urlparse(settings.uaas_validate_url or "")
        return JSONResponse({
            "mode": mode, "independent": mode == "real",
            "performed": False if mode != "real" else None,  # with real, performance is per report version
            "statement": {"not_performed": "Independent validation has not been performed.",
                          "mock": "Independent validation has not been performed. An internal development mock "
                                  "is configured for regression checks; it is not independent validation.",
                          "real": "UAAS is configured. Each report version shows whether it was validated."}[mode],
            "label": {"real": "Validator: UAAS", "mock": "Mock validation, not UAAS",
                      "not_performed": "Independent validation: Not performed"}[mode],
            "configured": mode == "real" and bool(settings.uaas_validate_token),
            "endpoint_host": u.hostname if mode == "real" else None,
            "credentials_configured": bool(settings.uaas_validate_token),
            "supported_versions": list(settings.supported_validator_versions),
            "trusted_names": list(settings.trusted_validator_names),
            "async": settings.validate_async,
            "connectivity": "not probed (the UAAS contract defines no health route here)" if mode == "real"
            else "local mock" if mode == "mock" else "no validator configured (deferred by design)",
            "interface_a_enabled": bool(settings.uaas_test_endpoint),
            "evidence_export": "/api/v1/evidence-exports/{report_id}",
        })

    @guard
    async def topology(request):
        from .orchestration.topology import topology as t
        from .workflow import orchestrator_name

        return JSONResponse({**t(), "active_orchestrator": orchestrator_name(settings)})

    return [
        Route("/oidc/.well-known/openid-configuration", oidc_discovery),
        Route("/oidc/jwks.json", oidc_jwks),
        Route("/oidc/users", oidc_users),
        Route("/oidc/token", oidc_token, methods=["POST"]),
        Route("/api/v1/me", me),
        Route("/api/v1/dashboard", dashboard),
        Route("/api/v1/audit", audit),
        Route("/api/v1/reports/{rid}/export.json", export_json),
        Route("/api/v1/reports/{rid}/export.pdf", export_pdf),
        Route("/api/v1/reports/{rid}/validation/raw", raw_validation),
        Route("/api/v1/evaluations", evaluations),
        Route("/api/v1/evaluations/run", run_eval, methods=["POST"]),
        Route("/api/v1/stress-tests/defaults", stress_defaults),
        Route("/api/v1/stress-tests", stress, methods=["POST"]),
        Route("/api/v1/validation/status", validation_status),
        Route("/api/v1/evidence-exports", evidence_index),
        Route("/api/v1/evidence/search", evidence_search),
        Route("/api/v1/evidence-exports/{rid}", evidence_export),
        Route("/api/v1/workflow/topology", topology),
    ]
