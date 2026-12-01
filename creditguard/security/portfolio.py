"""Restricted synthetic underwriting controls for portfolio deployments."""
from __future__ import annotations

from ..demo_data import ATLAS_DOCS, ATLAS_TASK


def enforce_portfolio_inputs(settings, task, documents, *, seed=None):
    """Allow only the canonical synthetic Atlas assessment in portfolio mode."""
    if not settings.portfolio_mode:
        return

    if seed is not None:
        raise PermissionError("Custom seeds are disabled in portfolio mode")

    expected = [(d["id"], d["text"]) for d in ATLAS_DOCS]

    try:
        supplied = [(d["id"], d["text"]) for d in documents]
    except (TypeError, KeyError):
        raise PermissionError("Only the approved synthetic dataset is permitted") from None

    if task != ATLAS_TASK or supplied != expected:
        raise PermissionError("Only the approved synthetic Atlas assessment is permitted")


# Exact method/path allowlist. Unlisted operations are unavailable.
import re

from starlette.responses import JSONResponse


_READ_PATHS = (
    r"/healthz",
    r"/health",
    r"/ready",
    r"/oidc/users",
    r"/oidc/jwks[.]json",
    r"/oidc/[.]well-known/openid-configuration",
    r"/api/v1/(me|config|dashboard|reports|audit|policies)",
    r"/api/v1/demo/scenarios",
    r"/api/v1/validation/status",
    r"/api/v1/workflow/topology",
    r"/api/v1/stress-tests/defaults",
    r"/api/v1/reports/[^/]+",
    r"/api/v1/reports/[^/]+/(export[.]json|export[.]pdf|tool-executions)",
    r"/api/v1/runs/[^/]+",
    r"/api/v1/evidence-exports",
    r"/api/v1/evidence-exports/[^/]+",
    r"/api/v1/evidence/search",
    r"/api/v2/(me|reports)",
    r"/api/v2/reports/[^/]+",
    r"/api/v2/evidence-exports/[^/]+",
    r"/api/v2/cases/[^/]+",
    r"/api/v2/cases/[^/]+/(history|events)",
)

_WRITE_PATHS = (
    r"/oidc/token",
    r"/api/v2/cases",
    r"/api/v2/cases/[^/]+/cancel",
    r"/api/v1/stress-tests",
)


def portfolio_route_allowed(method, path):
    patterns = {
        "GET": _READ_PATHS,
        "POST": _WRITE_PATHS,
    }.get(method, ())
    return any(re.fullmatch(pattern, path) for pattern in patterns)


class PortfolioRoutes:
    """Fail closed on operations outside the restricted demo contract."""

    def __init__(self, app):
        self.app = app
        self.state = app.state

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "http":
            if not portfolio_route_allowed(scope["method"], scope["path"]):
                response = JSONResponse(
                    {"error": "Operation unavailable in portfolio mode"},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
