"""One structured error shape for every failure: ``{"error", "code", "correlation_id", "details"}``."""
from __future__ import annotations

from .security import Forbidden, Unauthenticated


def error_body(message: str, code: str, correlation_id: str | None = None, details=None) -> dict:
    body = {"error": message, "code": code}
    if correlation_id:
        body["correlation_id"] = correlation_id
    if details:
        body["details"] = details
    return body


def map_exception(exc: BaseException) -> tuple[int, str, str]:
    """(status, code, message) for the exceptions the use cases raise. Anything else is a 500 without details."""
    from ..llm import LLMError
    from ..persistence.portfolio_quotas import PortfolioQuotaExceeded
    from ..persistence.workflow_state import WorkflowCancelled, WorkflowConflict
    from ..service import ReviewError

    if isinstance(exc, PortfolioQuotaExceeded):
        return 429, "portfolio_quota_exceeded", str(exc)
    if isinstance(exc, Unauthenticated):
        return 401, "unauthenticated", str(exc)
    if isinstance(exc, Forbidden):
        return 403, "forbidden", str(exc)
    if isinstance(exc, KeyError):
        return 404, "not_found", "Not found."
    if isinstance(exc, ReviewError):
        return 409, "conflict", str(exc)
    if isinstance(exc, (WorkflowConflict, WorkflowCancelled)):
        return 409, "workflow_conflict", str(exc) or "the workflow was cancelled"
    if isinstance(exc, PermissionError):
        return 403, "forbidden", str(exc)
    if isinstance(exc, LLMError):
        return (exc.status if 400 <= getattr(exc, "status", 0) < 600 else 502), "model_unavailable", \
            f"The language model could not be reached: {exc}"
    if isinstance(exc, ValueError):
        return 400, "bad_request", str(exc)
    return 500, "internal_error", "Internal error. Quote the correlation id when reporting it."


def validation_details(errors: list[dict]) -> list[dict]:
    """Pydantic validation errors without echoing submitted values (documents may be large or sensitive)."""
    return [{"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")} for e in errors]
