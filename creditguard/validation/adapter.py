"""Validation adapter: CreditGuard's only route to Interface B.

* ``mode = real``: POST to UAAS /api/v1/validate with UAAS's bearer token.
  Synchronous with a 60 s timeout for the MVP; set UAAS_VALIDATE_ASYNC=true to
  switch to 202 Accepted + polling GET /api/v1/validate/{validation_id}
  without code changes.
* ``mode = mock``: the labelled in-process mock (development and regression only).
* ``mode = not_performed``: the standalone default. No call is made, nothing is fabricated: the outcome says
  independent validation was not performed.

Timeout, connection failure or 5xx -> internal status UNAVAILABLE (report held).
The raw UAAS response is always preserved.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..config import Settings
from .mock import MockValidator
from .package import payload_sha256

NOT_PERFORMED = "not_performed"
NOT_PERFORMED_TEXT = "Independent validation has not been performed."


@dataclass
class ValidationOutcome:
    mode: str                 # real | mock | not_performed
    available: bool
    raw: dict | None          # UAAS response exactly as received
    request_sha256: str       # our own hash of the canonical request
    error: str | None = None

    @property
    def hash_matches(self) -> bool:
        return bool(self.raw) and self.raw.get("payload_sha256") == self.request_sha256


class ValidationAdapter:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.mode = settings.validator_mode
        self._mock = MockValidator() if self.mode == "mock" else None

    def validate(self, package: dict) -> ValidationOutcome:
        digest = payload_sha256(package)
        if self.mode == NOT_PERFORMED:
            return ValidationOutcome(NOT_PERFORMED, False, None, digest, NOT_PERFORMED_TEXT)
        if self._mock is not None:
            return ValidationOutcome("mock", True, self._mock.validate(package), digest)
        try:
            return self._real(package, digest)
        except Exception as exc:  # noqa: BLE001 - a validator answer must never crash the service
            return ValidationOutcome("real", False, None, digest, f"validator call failed: {type(exc).__name__}")

    def _poll(self, accepted, headers, digest):
        """Asynchronous submission (Phase 2.2, 3.2): every answer is parsed with a strict model before use.

        Returns the final 200 response, or a ValidationOutcome when the validation cannot be completed."""
        import requests
        from pydantic import ValidationError

        from .schemas import AsyncAccepted, AsyncPending

        def fail(msg):
            return ValidationOutcome("real", False, None, digest, msg)

        try:
            vid = AsyncAccepted.model_validate(_json_object(accepted) or {}).validation_id
        except ValidationError:
            return fail("UAAS accepted the request but its 202 body has no valid validation_id")
        if "/" in vid or "?" in vid or "#" in vid:
            return fail("UAAS returned a validation_id that cannot be used in a URL")
        deadline = time.monotonic() + self.s.validate_timeout_s
        while time.monotonic() < deadline:
            time.sleep(self.s.validate_poll_interval_s)
            poll = requests.get(f"{self.s.uaas_validate_url.rstrip('/')}/{vid}", headers=headers,
                                timeout=self.s.validate_timeout_s)
            if poll.status_code == 200:
                body = _json_object(poll)
                if body is not None and body.get("validation_id") != vid:
                    return ValidationOutcome("real", False, body, digest,
                                             "UAAS poll answered for a different validation_id")
                return poll
            if poll.status_code == 202:
                try:
                    pending = AsyncPending.model_validate(_json_object(poll) or {})
                except ValidationError:
                    return fail("UAAS poll returned a malformed pending response")
                if pending.validation_id != vid:
                    return fail("UAAS poll answered for a different validation_id")
                continue
            if poll.status_code >= 500:
                return fail(f"UAAS poll returned {poll.status_code}")
            return ValidationOutcome("real", False, _safe_json(poll), digest, f"UAAS poll returned {poll.status_code}")
        return fail("UAAS polling timed out")

    def _real(self, package: dict, digest: str) -> ValidationOutcome:
        import requests

        headers = {"Authorization": f"Bearer {self.s.uaas_validate_token}", "Content-Type": "application/json",
                   # correlation: the run and version this request validates; idempotency: the exact payload, so a
                   # retried submission of the same version cannot be counted as a second validation
                   "X-Correlation-ID": f"{package.get('run_id', 'run')}-v{package.get('version', 0)}"[:64],
                   "Idempotency-Key": digest}
        try:
            resp = requests.post(self.s.uaas_validate_url, json=package, headers=headers,
                                 timeout=self.s.validate_timeout_s)
            if resp.status_code == 202 and self.s.validate_async:
                resp = self._poll(resp, headers, digest)
                if isinstance(resp, ValidationOutcome):
                    return resp
            if resp.status_code >= 500:
                return ValidationOutcome("real", False, None, digest, f"UAAS returned {resp.status_code}")
            if resp.status_code != 200:
                return ValidationOutcome("real", False, _safe_json(resp), digest,
                                         f"UAAS rejected the request with {resp.status_code}")
            try:
                body = resp.json()
            except ValueError:
                return ValidationOutcome("real", False, None, digest, "UAAS returned a body that is not valid JSON")
            if not isinstance(body, dict):
                return ValidationOutcome("real", False, None, digest,
                                         f"UAAS returned JSON of type {type(body).__name__}, not an object")
            if not isinstance(body.get("validator"), dict) or body["validator"].get("mode") != "real":
                return ValidationOutcome("real", False, body, digest, "UAAS response did not declare mode real")
            return ValidationOutcome("real", True, body, digest)
        except requests.Timeout:
            return ValidationOutcome("real", False, None, digest, "UAAS timed out")
        except requests.RequestException as exc:
            return ValidationOutcome("real", False, None, digest, f"UAAS unreachable: {exc.__class__.__name__}")


def _json_object(resp):
    try:
        body = resp.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _safe_json(resp):
    try:
        return resp.json()
    except ValueError:
        return {"body": resp.text[:2000]}
