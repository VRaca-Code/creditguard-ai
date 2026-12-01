"""Authentication and role-based authorisation shared by the Starlette and FastAPI applications."""
from __future__ import annotations

import hmac

from ..security.identity import ROLES, AuthError, Principal


class Unauthenticated(Exception):
    pass


class Forbidden(Exception):
    pass


def bearer(authorization: str | None) -> str:
    auth = authorization or ""
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def principal_from_header(settings, verifier, authorization: str | None) -> Principal | None:
    """The verified caller. In demo/oidc mode only a valid signed token counts; legacy mode uses the API token."""
    token = bearer(authorization)
    if verifier is not None:
        if not token:
            return None
        try:
            principal = verifier.verify(token)
            if settings.portfolio_mode:
                if principal.sub not in ("u-analyst", "u-auditor"):
                    return None
                if principal.org != "org-demo":
                    return None
            return principal
        except AuthError:
            return None
    if not settings.api_token:  # legacy development mode without a token
        return Principal("dev-user", "Development user", settings.organisation_id, frozenset(ROLES), "none")
    if token and hmac.compare_digest(token, settings.api_token):
        return Principal("api-token", "API token", settings.organisation_id, frozenset(ROLES), "legacy-token")
    return None


def authorise(principal: Principal | None, permission: str | None, *, oidc: bool) -> Principal:
    if principal is None:
        raise Unauthenticated("Sign in: send a valid identity token." if oidc
                              else "Sign in with the CreditGuard API token.")
    if permission and not principal.can(permission):
        raise Forbidden(f"Your role does not allow this ({permission}).")
    return principal
