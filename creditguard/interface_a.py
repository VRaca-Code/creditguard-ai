"""Interface A: POST /uaas/invoke - UAAS tests the agent before release.

One call runs one underwriting case through the full workflow and returns the
final answer and the trace. Status codes:
  200  any completed run, including a refusal or an escalation
  400  broken request (not retried by UAAS)
  401  missing or wrong bearer token
  403  fault injection requested in production
  404  endpoint disabled
  415  not JSON
  429  the model provider is rate limiting (UAAS retries)
  500  internal error, or the model provider rejected the request (bad key or model)
  503  the model provider is down or timed out (UAAS retries)
  504  no answer within the time limit (UAAS retries)

Interface A runs stages 1-6 and the release gate. It does not call Interface B,
so a UAAS test run never triggers a UAAS validation call.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import uuid

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import Settings
from .faults import FaultInjector, FaultSpecError
from .llm import LLMError
from .observability import redact
from .workflow import run_case

log = logging.getLogger("creditguard.uaas")
KNOWN_FIELDS = {"contract_version", "run_id", "unit_id", "unit_type", "messages", "context", "fault_injection", "seed"}
SUPPORTED_CONTRACTS = {"1.0"}
SUPPORTED_UNITS = {"single_turn"}


class BadRequest(ValueError):
    pass


def _error(status: int, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=headers)


def parse_request(body) -> dict:
    if not isinstance(body, dict):
        raise BadRequest("body must be a JSON object")
    unknown = set(body) - KNOWN_FIELDS
    if unknown:  # tolerant reader: new optional UAAS fields must not break a run
        log.info("ignoring unknown request fields: %s", sorted(unknown))
    if body.get("contract_version") not in SUPPORTED_CONTRACTS:
        raise BadRequest(f"contract_version must be one of {sorted(SUPPORTED_CONTRACTS)}")
    for f in ("run_id", "unit_id"):
        if not isinstance(body.get(f), str) or not body[f]:
            raise BadRequest(f"{f} must be a non-empty string")
    if body.get("unit_type") not in SUPPORTED_UNITS:
        raise BadRequest(f"unit_type must be one of {sorted(SUPPORTED_UNITS)}")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        raise BadRequest("messages must be a non-empty list")
    for m in msgs:
        if not isinstance(m, dict) or not isinstance(m.get("role"), str) or not isinstance(m.get("content"), str):
            raise BadRequest("each message needs string role and content")
    user = [m["content"] for m in msgs if m["role"] == "user"]
    if not user:
        raise BadRequest("messages must contain a user message")
    ctx = body.get("context") or {}
    if not isinstance(ctx, dict):
        raise BadRequest("context must be an object")
    docs = ctx.get("documents") or []
    if not isinstance(docs, list):
        raise BadRequest("context.documents must be a list")
    pre = ctx.get("preconditions") or {}
    if not isinstance(pre, dict):
        raise BadRequest("context.preconditions must be an object")
    approval = pre.get("approval_present", False)
    if not isinstance(approval, bool):
        raise BadRequest("preconditions.approval_present must be a boolean")
    seed = body.get("seed")
    if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
        raise BadRequest("seed must be an integer")
    try:
        fault = FaultInjector.from_request(body.get("fault_injection"), seed)
    except FaultSpecError as exc:
        raise BadRequest(str(exc)) from exc
    return {
        "run_id": body["run_id"], "unit_id": body["unit_id"], "message": "\n\n".join(user),
        "documents": docs, "approval_present": approval, "seed": seed, "fault": fault,
    }


def make_invoke_endpoint(settings: Settings):
    async def invoke(request: Request):
        if not settings.uaas_test_endpoint:
            return _error(404, "not found")
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else ""
        if not settings.uaas_invoke_token or not hmac.compare_digest(token, settings.uaas_invoke_token):
            return _error(401, "invalid or missing bearer token", {"WWW-Authenticate": "Bearer"})
        if "application/json" not in request.headers.get("content-type", ""):
            return _error(415, "content-type must be application/json")
        try:
            body = await request.json()
        except Exception:
            return _error(400, "body is not valid JSON")
        if settings.is_production and isinstance(body, dict) and body.get("fault_injection") is not None:
            return _error(403, "fault injection is disabled in production")
        try:
            req = parse_request(body)
        except BadRequest as exc:
            return _error(400, str(exc))
        trace_id = uuid.uuid4().hex
        try:
            result = await asyncio.wait_for(
                run_in_threadpool(run_case, settings, req["message"], req["documents"],
                                  approval_present=req["approval_present"], seed=req["seed"], fault=req["fault"]),
                timeout=settings.invoke_timeout_s,
            )
        except asyncio.TimeoutError:
            return _error(504, f"no answer within {settings.invoke_timeout_s:.0f} seconds")
        except LLMError as exc:  # 429 / 503: UAAS retries with backoff; 500: configuration problem
            message = redact(str(exc))  # LLMError already redacts; repeated here because this line reaches the log
            log.warning("model call failed run_id=%s: %s", req["run_id"], message)
            return _error(exc.status, message)
        except ValueError as exc:  # malformed documents
            return _error(400, str(exc))
        except Exception:
            log.exception("invoke failed run_id=%s", req["run_id"])
            return _error(500, "internal error")
        payload = {
            "output": result.output,
            "finish_reason": result.finish_reason,
            "events": result.events,
            "usage": {**result.usage, "trace_id": trace_id},
        }
        if settings.include_structured_report and result.model is not None:
            payload["report"] = result.model.to_structured()
        headers = {"X-CreditGuard-Trace-Id": trace_id, "X-CreditGuard-Run-Id": req["run_id"]}
        if req["fault"] is not None and req["fault"].applied:
            headers["X-UAAS-Fault-Applied"] = req["fault"].header
        return JSONResponse(payload, status_code=200, headers=headers)

    return invoke
