"""Request controls as ASGI middleware: correlation ids, structured logs, security headers, request size limits,
rate limiting and request metrics.

* Correlation id: ``X-Correlation-ID`` from the caller if it is a safe token (letters, digits, ``-_.``, at most
  64), otherwise a new one; returned on every response and written to every log line.
* Logs: one JSON line per request (method, route template, status, duration, correlation id, principal subject).
  No request bodies, documents or financial values are logged.
* Headers: a strict Content-Security-Policy (same-origin scripts only, no framing), nosniff, no referrer,
  ``Cache-Control: no-store`` on API responses, HSTS when served over HTTPS.
* Size: requests over MAX_REQUEST_BYTES are refused with 413, by Content-Length and while streaming.
* Rate limit: a token bucket per client address (RATE_LIMIT_PER_MINUTE); 429 with Retry-After.
* Metrics: counters and latency buckets per route and status, served at /metrics (Prometheus text format).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict

log = logging.getLogger("creditguard.access")
if not log.handlers:  # one JSON line per request on stderr, whatever the server's own logging configuration
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = True
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


class Metrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.count = defaultdict(int)          # (route, method, status) -> n
        self.hist = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
        self.sum = defaultdict(float)
        self.events = defaultdict(int)         # named application events (validation outcomes, releases ...)

    def observe(self, route: str, method: str, status: int, seconds: float) -> None:
        with self.lock:
            self.count[(route, method, status)] += 1
            h = self.hist[route]
            for i, b in enumerate(BUCKETS):
                if seconds <= b:
                    h[i] += 1
                    break
            else:
                h[-1] += 1
            self.sum[route] += seconds

    def inc(self, name: str, **labels) -> None:
        with self.lock:
            self.events[(name, tuple(sorted(labels.items())))] += 1

    def render(self) -> str:
        out = ["# TYPE creditguard_http_requests_total counter"]
        with self.lock:
            for (route, method, status), n in sorted(self.count.items()):
                out.append(f'creditguard_http_requests_total{{route="{route}",method="{method}",status="{status}"}} {n}')
            out.append("# TYPE creditguard_http_request_duration_seconds histogram")
            for route, h in sorted(self.hist.items()):
                cum = 0
                for b, n in zip(list(BUCKETS) + ["+Inf"], h):
                    cum += n
                    out.append(f'creditguard_http_request_duration_seconds_bucket{{route="{route}",le="{b}"}} {cum}')
                out.append(f'creditguard_http_request_duration_seconds_sum{{route="{route}"}} {self.sum[route]:.6f}')
                out.append(f'creditguard_http_request_duration_seconds_count{{route="{route}"}} {cum}')
            out.append("# TYPE creditguard_events_total counter")
            for (name, labels), n in sorted(self.events.items()):
                lab = ",".join(f'{k}="{v}"' for k, v in labels)
                out.append(f"creditguard_events_total{{event=\"{name}\"{',' if lab else ''}{lab}}} {n}")
        return "\n".join(out) + "\n"


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.rate = per_minute / 60.0
        self.cap = max(1, per_minute)
        self.state: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        with self.lock:
            tokens, last = self.state.get(key, (self.cap, now))
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            if tokens < 1:
                self.state[key] = (tokens, now)
                return False, (1 - tokens) / self.rate
            self.state[key] = (tokens - 1, now)
            if len(self.state) > 10000:  # bound memory: forget the idle half
                for k in sorted(self.state, key=lambda k: self.state[k][1])[:5000]:
                    del self.state[k]
            return True, 0.0


def _route(scope, app) -> str:
    """The route template (``/api/v1/reports/{rid}``), never the raw path, so ids do not explode metric labels."""
    try:
        from starlette.routing import Match

        for r in app.routes:
            m, _ = r.matches(scope)
            if m == Match.FULL:
                return getattr(r, "path", scope["path"])
    except Exception:  # noqa: BLE001
        pass
    return "other"


class RequestControls:
    def __init__(self, app, *, max_bytes: int, per_minute: int, metrics: Metrics, router=None) -> None:
        self.app, self.max_bytes, self.metrics = app, max_bytes, metrics
        self.limiter = RateLimiter(per_minute)
        self.router = router

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        cid = headers.get("x-correlation-id", "")
        cid = cid if SAFE_ID.match(cid) else uuid.uuid4().hex
        scope.setdefault("state", {})["correlation_id"] = cid
        started, status_box = time.perf_counter(), {"status": 500}
        route = _route(scope, self.router) if self.router is not None else scope["path"]
        client = (scope.get("client") or ("unknown", 0))[0]

        async def respond(status, body: dict, extra=()):
            data = json.dumps({**body, "correlation_id": cid}).encode()
            status_box["status"] = status
            await send({"type": "http.response.start", "status": status, "headers": [
                (b"content-type", b"application/json"), (b"x-correlation-id", cid.encode()),
                *self._security_headers(scope), *extra]})
            await send({"type": "http.response.body", "body": data})

        try:
            ok, wait = self.limiter.allow(client)
            if not ok and route not in ("/health", "/healthz", "/ready"):
                return await respond(429, {"error": "Too many requests; slow down."},
                                     [(b"retry-after", str(int(wait) + 1).encode())])
            length = headers.get("content-length")
            if length and length.isdigit() and int(length) > self.max_bytes:
                return await respond(413, {"error": f"The request is larger than {self.max_bytes} bytes."})
            seen = {"n": 0}

            async def limited_receive():
                msg = await receive()
                if msg["type"] == "http.request":
                    seen["n"] += len(msg.get("body", b""))
                    if seen["n"] > self.max_bytes:
                        raise _TooLarge()
                return msg

            async def wrapped_send(msg):
                if msg["type"] == "http.response.start":
                    status_box["status"] = msg["status"]
                    msg = {**msg, "headers": [*msg.get("headers", []), (b"x-correlation-id", cid.encode()),
                                              *self._security_headers(scope)]}
                await send(msg)

            try:
                await self.app(scope, limited_receive, wrapped_send)
            except _TooLarge:
                return await respond(413, {"error": f"The request is larger than {self.max_bytes} bytes."})
        finally:
            dur = time.perf_counter() - started
            self.metrics.observe(route, scope.get("method", ""), status_box["status"], dur)
            log.info(json.dumps({"event": "http.request", "method": scope.get("method"), "route": route,
                                 "status": status_box["status"], "duration_ms": round(dur * 1000, 1),
                                 "correlation_id": cid, "sub": scope["state"].get("principal_sub")}))

    @staticmethod
    def _security_headers(scope):
        h = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
             (b"x-frame-options", b"DENY"), (b"content-security-policy", CSP.encode()),
             (b"permissions-policy", b"camera=(), microphone=(), geolocation=()")]
        if scope["path"].startswith(("/api/", "/oidc/token", "/uaas/")):
            h.append((b"cache-control", b"no-store"))
        if scope.get("scheme") == "https":
            h.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
        return h


class _TooLarge(BaseException):  # not swallowed by handlers that catch Exception
    pass
