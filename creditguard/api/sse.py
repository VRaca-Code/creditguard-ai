"""Server-sent events: the wire format and the workflow event stream.

Each event has an ``id`` (monotonic per stream), an ``event`` name and JSON ``data``. A comment heartbeat keeps
proxies from closing an idle stream while a slow model call runs.
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator


def frame(data: dict, *, event: str | None = None, id: int | None = None) -> str:
    lines = []
    if id is not None:
        lines.append(f"id: {id}")
    if event:
        lines.append(f"event: {event}")
    payload = json.dumps(data, default=str, separators=(",", ":"))
    lines += [f"data: {part}" for part in payload.split("\n")]
    return "\n".join(lines) + "\n\n"


def event_name(ev: dict) -> str:
    """started | node | update | interrupt | status | error, from the workflow's own event dicts."""
    t = ev.get("type")
    if t in ("started", "status", "error", "interrupt"):
        return t
    if "node" in ev and "phase" in ev:
        return "node"
    return "update"


async def workflow_events(source: AsyncIterator[dict], heartbeat_s: float = 15.0) -> AsyncIterator[str]:
    """Frames for every event of ``source``; heartbeats while it is quiet; a final error frame if it fails."""
    it = source.__aiter__()
    n = 0
    while True:
        nxt = asyncio.ensure_future(it.__anext__())
        while True:
            done, _ = await asyncio.wait({nxt}, timeout=heartbeat_s)
            if done:
                break
            yield ": heartbeat\n\n"
        try:
            ev = nxt.result()
        except StopAsyncIteration:
            return
        except Exception as exc:  # noqa: BLE001 - the stream reports the failure instead of breaking silently
            n += 1
            yield frame({"type": "error", "error": type(exc).__name__, "message": str(exc)[:500]}, event="error", id=n)
            return
        n += 1
        yield frame(ev, event=event_name(ev), id=n)
