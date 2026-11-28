"""Chronological audit trail, assembled from the records CreditGuard keeps for every report version.

Sources: report state transitions (creation, validation, enforcement, supersession, review, release), the
validation submission and result of each version, remediation corrections, reviewer commentary, and the trusted
tool execution records. Nothing is written here; it reads the stored records, so it cannot drift from them.
"""
from __future__ import annotations


def events_for(r: dict) -> list[dict]:
    rid, base = r["report_id"], {"report_id": r["report_id"], "case_id": r["case_id"], "run_id": r["run_id"],
                                 "version": r["version"]}
    out = []
    for s in r.get("state_history") or []:
        out.append({**base, "at": s["at"], "type": "report.state", "actor": s["by"], "detail": s["state"]})
    v, dec = r.get("validation") or {}, r.get("decision") or {}
    raw = v.get("raw") if isinstance(v.get("raw"), dict) else {}
    created = r.get("created") or 0
    if v.get("mode") == "not_performed":
        out.append({**base, "at": created, "type": "validation.not_performed", "actor": "creditguard",
                    "detail": "Independent validation not performed; no validator was called"})
    else:
        out.append({**base, "at": created, "type": "validation.submitted", "actor": "creditguard",
                    "detail": f"{v.get('mode')} validator; request sha256 {r.get('request_sha256')}"})
    if v.get("mode") != "not_performed":
        out.append({**base, "at": created, "type": "validation.result", "actor": (raw.get("validator") or {}).get("name")
                if isinstance(raw.get("validator"), dict) else v.get("mode"),
                    "detail": f"{raw.get('validation_id')}: {dec.get('uaas_status')} -> {dec.get('internal_status')}"
                              if raw else f"unavailable: {v.get('error')}"})
    out.append({**base, "at": created, "type": "enforcement.decision", "actor": "enforcement gateway",
                "detail": f"{dec.get('action')}; " + "; ".join((dec.get("reasons") or [])[:2])})
    for t in (r.get("package") or {}).get("tool_executions") or []:
        out.append({**base, "at": created, "type": "tool.execution", "actor": t["calling_agent"],
                    "detail": f"{t['execution_id']} {t['tool_id']} {t['status']}"})
    rem = r.get("remediation") or {}
    for c in rem.get("corrections") or []:
        out.append({**base, "at": created, "type": "remediation.correction", "actor": c["agent"],
                    "detail": f"{c['action']} {c['target']}: {c['before']} -> {c['after']} (finding {c['finding_id']})"})
    for c in r.get("commentary") or []:
        out.append({**base, "at": c["at"], "type": "review.commentary", "actor": c["author"],
                    "detail": f"{c.get('kind', 'comment')}; " + ("authenticated; " if c["authenticated"] else "")
                              + "not validated"})
    sr = r.get("standalone_review") or {}
    if sr:
        out.append({**base, "at": sr.get("at", 0), "type": "review.standalone_approval", "actor": sr.get("reviewer"),
                    "detail": f"{sr.get('designation')}; authenticated: {sr.get('authenticated')}"})
    rev = r.get("review") or {}
    if rev:
        out.append({**base, "at": rev.get("at", 0), "type": "review.release", "actor": rev.get("reviewer"),
                    "detail": f"authenticated: {rev.get('authenticated')}; acknowledged: {rev.get('acknowledged')}"})
    return out


def trail(reports: list[dict], *, case_id: str | None = None, type_prefix: str | None = None,
          limit: int = 500, offset: int = 0) -> dict:
    ev = [e for r in reports if not case_id or r["case_id"] == case_id for e in events_for(r)]
    if type_prefix:
        ev = [e for e in ev if e["type"].startswith(type_prefix)]
    ev.sort(key=lambda e: (e["at"], e["report_id"], e["type"]))
    return {"total": len(ev), "offset": offset, "limit": limit, "events": ev[offset: offset + limit]}
