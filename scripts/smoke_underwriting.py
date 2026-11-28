"""Underwriting smoke test against a running CreditGuard deployment (Docker Compose, or any server).

One complete Atlas Manufacturing assessment through the public API:
  sign in (demo identity) -> upload the documents (one as a real PDF) -> run the agents -> check the
  deterministic calculations and the source evidence -> authenticated standalone review -> PDF and JSON reports
  -> execution evidence export. Independent validation must be reported as not performed throughout.

    python scripts/smoke_underwriting.py --base http://localhost:8000 --mode langgraph   # Docker stack
    python scripts/smoke_underwriting.py --base http://localhost:8000 --mode direct      # no LangGraph

Writes a JSON log of every step (--log). Exits non-zero on the first failed check.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Smoke:
    def __init__(self, base: str):
        self.base, self.steps = base.rstrip("/"), []

    def step(self, name: str, ok: bool, **detail):
        self.steps.append({"step": name, "ok": ok, "at": time.time(), **detail})
        print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if not ok else ""))
        if not ok:
            raise SystemExit(1)

    def req(self, method, path, body=None, token=None, raw=False, headers=None, data=None):
        h = {"content-type": "application/json", **(headers or {})}
        if token:
            h["authorization"] = f"Bearer {token}"
        payload = data if data is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.urlopen(urllib.request.Request(self.base + path, data=payload, method=method, headers=h),
                                   timeout=600)
        out = r.read()
        return (out, dict(r.headers)) if raw else json.loads(out or b"null")

    def token(self, user):
        return self.req("POST", "/oidc/token", {"user": user})["access_token"]


def pdf_bytes(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in text.splitlines():
        if line.startswith("=== Page"):
            c.showPage()
            y = 800
            continue
        c.drawString(40, y, line)
        y -= 14
    c.save()
    return buf.getvalue()


def multipart(files: list[tuple[str, bytes, str]]) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    out = b""
    for name, content, ctype in files:
        out += (f"--{b}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode() + content + b"\r\n"
    return out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--mode", choices=["langgraph", "direct"], default="langgraph")
    ap.add_argument("--log", default=str(ROOT / "docs" / "evidence" / "smoke-underwriting.json"))
    a = ap.parse_args()
    s = Smoke(a.base)
    from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK

    try:
        ready = s.req("GET", "/ready")
        s.step("server ready", bool(ready.get("ready", True)), ready=ready)
        analyst, reviewer, auditor = s.token("u-analyst"), s.token("u-reviewer"), s.token("u-auditor")
        s.step("demo sign-in", all((analyst, reviewer, auditor)))
        cfg = s.req("GET", "/api/v1/config", token=auditor)
        s.step("independent validation not performed", cfg.get("independent_validation") == "NOT_PERFORMED", cfg=cfg)

        files = [(f"{d['id']}.pdf", pdf_bytes(d["text"]), "application/pdf") if i == 0 else
                 (f"{d['id']}.txt", d["text"].encode(), "text/plain") for i, d in enumerate(ATLAS_DOCS)]
        body, ctype = multipart(files)
        ex = s.req("POST", "/api/v1/documents/extract", token=analyst, data=body, headers={"content-type": ctype})
        docs = [{"id": d["id"], "text": d["text"]} for d in ex["documents"]]
        s.step("documents uploaded and extracted (one real PDF)", len(docs) == len(ATLAS_DOCS), count=len(docs))

        t0 = time.time()
        if a.mode == "langgraph":
            raw, hdr = s.req("POST", "/api/v2/cases?stream=true", {"task": ATLAS_TASK, "documents": docs},
                             token=analyst, raw=True)
            events = [json.loads(ln[6:]) for ln in raw.decode().splitlines() if ln.startswith("data: ")]
            thread = next(e["thread_id"] for e in events if e.get("type") == "started")
            ended = {e.get("node") for e in events if e.get("phase") == "end"}
            s.step("LangGraph workflow streamed every agent node", {"document_agent", "financial_agent", "risk_agent",
                   "reporting_agent", "enforcement"} <= ended, ended=sorted(ended))
            st = s.req("GET", f"/api/v2/cases/{thread}", token=reviewer)
            s.step("paused at the human-review interrupt", st["next"] == ["human_review"], status=st.get("status"))
            rid = st["report_id"]
        else:
            out = s.req("POST", "/api/v1/assessments", {"task": ATLAS_TASK, "documents": docs}, token=analyst)
            rid, thread = out["report"]["report_id"], None
        s.step("agents completed", True, seconds=round(time.time() - t0, 2), report_id=rid)

        r = s.req("GET", f"/api/v1/reports/{rid}", token=reviewer)
        calcs = {k["metric"]: str(k["result"]) for k in r["package"]["calculations"]}
        s.step("deterministic calculations", calcs.get("dscr") == "1.25" and calcs.get("debt_to_ebitda") == "1.60",
               calcs=calcs)
        cited = all(c["citation"] and c["citation"]["excerpt"] for c in r["package"]["claims"])
        s.step("every figure cites a source excerpt", cited, claims=len(r["package"]["claims"]))
        s.step("model usage recorded", bool(r["usage"].get("execution_mode")), usage=r["usage"])

        if thread:
            done = s.req("POST", f"/api/v2/cases/{thread}/review",
                         {"action": "approve", "acknowledge_not_validated": True}, token=reviewer)
            ok = done.get("status") == "standalone_approved"
        else:
            done = s.req("POST", f"/api/v1/reports/{rid}/standalone-approval", {"acknowledge_not_validated": True},
                         token=reviewer)
            ok = done.get("state") == "STANDALONE_APPROVED"
        s.step("authenticated standalone review", ok)

        pdf, _ = s.req("GET", f"/api/v1/reports/{rid}/export.pdf", token=reviewer, raw=True)
        js = s.req("GET", f"/api/v1/reports/{rid}/export.json", token=reviewer)
        s.step("PDF report", pdf[:4] == b"%PDF", bytes=len(pdf))
        s.step("JSON report states not performed", js["validation_banner"].startswith(
            "Independent validation: Not performed.") and len(js["sections"]) == 20)
        ev = s.req("GET", f"/api/v1/evidence-exports/{rid}", token=auditor)
        s.step("execution evidence export", ev["is_validation_report"] is False
               and ev["independent_validation"]["status"] == "NOT_PERFORMED"
               and all(t.get("started_at") for t in ev["tool_executions"]), tools=len(ev["tool_executions"]))
    finally:
        Path(a.log).parent.mkdir(parents=True, exist_ok=True)
        Path(a.log).write_text(json.dumps({"base": a.base, "mode": a.mode, "steps": s.steps}, indent=2, default=str))
    print(f"smoke passed ({len(s.steps)} checks); log: {a.log}")


if __name__ == "__main__":
    main()
