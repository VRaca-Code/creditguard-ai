"""Normalised business records, written in the same transaction as the report version they describe.

The report row keeps the canonical, hashed JSON (the evidence of record). These tables hold the same facts as
typed, indexed rows, so cases, documents, agent executions, tool records, claims, calculations, reviews and audit
events can be queried and joined directly. The SQL is portable: the same statements run on PostgreSQL (verified
against a real PostgreSQL 16 server in ``tests/postgres``) and on SQLite (development).
"""
from __future__ import annotations

import json
import re
import time

# SQLite equivalents of the normalised tables in sql/0001_core.sql (development store only)
SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS portfolio_executions (
    thread_id TEXT PRIMARY KEY NOT NULL,
    utc_day TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    llm_attempts INTEGER NOT NULL DEFAULT 0,
    CHECK (llm_attempts >= 0),
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);
CREATE INDEX IF NOT EXISTS portfolio_executions_day
    ON portfolio_executions (utc_day);

CREATE TABLE IF NOT EXISTS credit_cases (organisation_id TEXT NOT NULL, case_id TEXT NOT NULL, company TEXT,
  period TEXT, currency TEXT, latest_report_id TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (organisation_id, case_id));
CREATE TABLE IF NOT EXISTS documents (organisation_id TEXT NOT NULL, sha256 TEXT NOT NULL, document_id TEXT NOT NULL,
  case_id TEXT, period TEXT, unit_header TEXT, currency TEXT, page_count INTEGER NOT NULL, content TEXT NOT NULL,
  trusted INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, PRIMARY KEY (organisation_id, sha256));
CREATE TABLE IF NOT EXISTS document_chunks (organisation_id TEXT NOT NULL, sha256 TEXT NOT NULL,
  chunk_no INTEGER NOT NULL, document_id TEXT NOT NULL, case_id TEXT, period TEXT, page INTEGER NOT NULL,
  content TEXT NOT NULL, embedding TEXT, embedding_model TEXT, PRIMARY KEY (organisation_id, sha256, chunk_no));
CREATE TABLE IF NOT EXISTS agent_executions (report_id TEXT NOT NULL, agent TEXT NOT NULL, position INTEGER NOT NULL,
  tool_calls INTEGER NOT NULL, outputs TEXT NOT NULL, PRIMARY KEY (report_id, agent));
CREATE TABLE IF NOT EXISTS tool_executions (report_id TEXT NOT NULL, execution_id TEXT NOT NULL,
  organisation_id TEXT, calling_agent TEXT NOT NULL, tool_id TEXT NOT NULL, tool_version TEXT, status TEXT NOT NULL,
  error TEXT, started_at TEXT, completed_at TEXT, duration_ms REAL, attempt INTEGER NOT NULL DEFAULT 1,
  retry_of TEXT, inputs TEXT, outputs TEXT, record_sha256 TEXT NOT NULL, PRIMARY KEY (report_id, execution_id));
CREATE TABLE IF NOT EXISTS claims (report_id TEXT NOT NULL, claim_id TEXT NOT NULL, field TEXT NOT NULL, period TEXT,
  value TEXT, currency TEXT, document_id TEXT, page INTEGER, excerpt TEXT, PRIMARY KEY (report_id, claim_id));
CREATE TABLE IF NOT EXISTS calculations (report_id TEXT NOT NULL, calc_id TEXT NOT NULL, metric TEXT NOT NULL,
  formula_id TEXT, result TEXT, unit TEXT, tool_execution_id TEXT, inputs TEXT, PRIMARY KEY (report_id, calc_id));
CREATE TABLE IF NOT EXISTS reviews (review_id INTEGER PRIMARY KEY AUTOINCREMENT, report_id TEXT NOT NULL,
  organisation_id TEXT, kind TEXT NOT NULL, reviewer TEXT NOT NULL, reviewer_id TEXT, prepared_by TEXT,
  authenticated INTEGER NOT NULL, record TEXT NOT NULL, at REAL NOT NULL, UNIQUE (report_id, kind));
CREATE TABLE IF NOT EXISTS audit_events (event_id INTEGER PRIMARY KEY AUTOINCREMENT, organisation_id TEXT,
  report_id TEXT, case_id TEXT, type TEXT NOT NULL, actor TEXT, detail TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS workflow_runs (run_key TEXT PRIMARY KEY, organisation_id TEXT, case_id TEXT,
  status TEXT NOT NULL, cancel_requested INTEGER NOT NULL DEFAULT 0, cancel_reason TEXT, lease_owner TEXT,
  lease_until REAL, last_stage TEXT, error TEXT, inputs_sha256 TEXT NOT NULL, created_at REAL NOT NULL,
  updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS workflow_stage_outputs (run_key TEXT NOT NULL, stage TEXT NOT NULL,
  position INTEGER NOT NULL, summary TEXT NOT NULL, snapshot TEXT NOT NULL, llm_calls INTEGER NOT NULL,
  tool_records INTEGER NOT NULL, completed_at REAL NOT NULL, PRIMARY KEY (run_key, stage));
"""

PAGE_RE = re.compile(r"^=== Page (\d+) ===\s*$", re.M)
AGENTS = ("orchestrator", "document_agent", "research_agent", "financial_agent", "risk_agent", "reporting_agent")


def _json(db) -> str:
    return "CAST(? AS jsonb)" if db.dialect == "postgresql" else "?"


def _ts(db) -> str:
    return "CAST(? AS timestamptz)" if db.dialect == "postgresql" else "?"


def _bool(db, v: bool):
    return bool(v) if db.dialect == "postgresql" else int(bool(v))


def pages_of(text: str) -> list[tuple[int, str]]:
    """``=== Page N ===`` markers split a document; text before the first marker is page 1."""
    parts = PAGE_RE.split(text)
    out = [(1, parts[0])] if parts[0].strip() else []
    for i in range(1, len(parts), 2):
        out.append((int(parts[i]), parts[i + 1]))
    return out or [(1, text)]


def chunks_of(text: str, max_lines: int = 6) -> list[tuple[int, str]]:
    """Page-aware chunks of at most ``max_lines`` non-empty lines: (page, content)."""
    out = []
    for page, body in pages_of(text):
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        for i in range(0, len(lines), max_lines):
            out.append((page, "\n".join(lines[i:i + max_lines])))
    return out


def audit(db, *, type: str, organisation_id=None, report_id=None, case_id=None, actor=None, detail=None) -> None:
    db.execute("INSERT INTO audit_events (organisation_id, report_id, case_id, type, actor, detail, at) "
               "VALUES (?,?,?,?,?,?,?)", (organisation_id, report_id, case_id, type, actor, detail, time.time()))


def upsert_documents(db, organisation_id: str, case_id: str | None, docs: list[dict], embedder=None) -> int:
    """Store documents and their page-aware chunks once per organisation and content hash (idempotent)."""
    import hashlib

    now, n = time.time(), 0
    for d in docs:
        text = d.get("text") or ""
        sha = d.get("sha256") or hashlib.sha256(text.encode()).hexdigest()
        pages = pages_of(text)
        cur = db.execute(
            "INSERT INTO documents (organisation_id, sha256, document_id, case_id, period, unit_header, currency, "
            "page_count, content, trusted, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (organisation_id, sha, d.get("document_id") or d.get("id"), case_id, d.get("period"),
             d.get("unit_header"), d.get("currency"), len(pages), text, _bool(db, False), now))
        if cur.rowcount == 1:
            n += 1
            for no, (page, content) in enumerate(chunks_of(text)):
                db.execute("INSERT INTO document_chunks (organisation_id, sha256, chunk_no, document_id, case_id, "
                           "period, page, content) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                           (organisation_id, sha, no, d.get("document_id") or d.get("id"), case_id,
                            d.get("period"), page, content))
            if embedder is not None:
                from .retrieval import embed_document

                embed_document(db, organisation_id, sha, embedder)
    return n


def project_version(db, report_id: str, package: dict, *, organisation_id: str | None, prepared_by: str | None,
                    usage: dict | None = None, embedder=None) -> None:
    """Write the normalised rows for one report version. Call inside the transaction that inserted it."""
    org = organisation_id
    st = (package.get("report") or {}).get("structured") or {}
    case_id, now = package.get("case_id"), time.time()
    existing = db.execute("SELECT 1 FROM credit_cases WHERE organisation_id=? AND case_id=?",
                          (org, case_id)).fetchone()
    if existing:
        db.execute("UPDATE credit_cases SET latest_report_id=?, updated_at=?, company=COALESCE(?, company), "
                   "period=COALESCE(?, period), currency=COALESCE(?, currency) "
                   "WHERE organisation_id=? AND case_id=?",
                   (report_id, now, st.get("company"), st.get("period"), st.get("currency"), org, case_id))
    else:
        db.execute("INSERT INTO credit_cases (organisation_id, case_id, company, period, currency, latest_report_id, "
                   "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (org, case_id, st.get("company"), st.get("period"), st.get("currency"), report_id, now, now))
    docs = [{**{k: d.get(k) for k in ("document_id", "sha256", "period", "unit_header", "currency")},
             "text": "\n".join(f"=== Page {pg['page']} ===\n{pg['text']}" for pg in d.get("pages") or [])}
            for d in package.get("documents") or []]
    upsert_documents(db, org, case_id, docs, embedder=embedder)
    tools = package.get("tool_executions") or []
    for i, agent in enumerate(AGENTS):
        mine = [t for t in tools if t.get("calling_agent") == agent]
        outputs = {"tool_execution_ids": [t["execution_id"] for t in mine]}
        if agent == "document_agent":
            outputs["claims"] = [c.get("claim_id") for c in package.get("claims") or []]
        elif agent == "financial_agent":
            outputs["calculations"] = [k.get("calc_id") for k in package.get("calculations") or []]
        elif agent == "risk_agent":
            outputs["key_risks"] = st.get("key_risks")
        elif agent == "reporting_agent":
            outputs["conclusion"] = st.get("conclusion")
        db.execute(f"INSERT INTO agent_executions (report_id, agent, position, tool_calls, outputs) "
                   f"VALUES (?,?,?,?,{_json(db)}) ON CONFLICT DO NOTHING",
                   (report_id, agent, i, len(mine), json.dumps(outputs, default=str)))
    for t in tools:
        db.execute(
            f"INSERT INTO tool_executions (report_id, execution_id, organisation_id, calling_agent, tool_id, "
            f"tool_version, status, error, started_at, completed_at, duration_ms, attempt, retry_of, inputs, outputs, "
            f"record_sha256) VALUES (?,?,?,?,?,?,?,?,{_ts(db)},{_ts(db)},?,?,?,{_json(db)},{_json(db)},?) "
            f"ON CONFLICT DO NOTHING",
            (report_id, t["execution_id"], org, t["calling_agent"], t["tool_id"], t.get("tool_version"), t["status"],
             t.get("error"), t.get("started_at"), t.get("completed_at"), t.get("duration_ms"), t.get("attempt") or 1,
             t.get("retry_of"), json.dumps(t.get("inputs"), default=str), json.dumps(t.get("outputs"), default=str),
             t.get("record_sha256") or ""))
    for c in package.get("claims") or []:
        cite = c.get("citation") or {}
        db.execute("INSERT INTO claims (report_id, claim_id, field, period, value, currency, document_id, page, "
                   "excerpt) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                   (report_id, c["claim_id"], c.get("field"), c.get("period"),
                    None if c.get("value") is None else str(c.get("value")), c.get("currency"),
                    cite.get("document_id"), cite.get("page"), cite.get("excerpt")))
    for k in package.get("calculations") or []:
        db.execute(f"INSERT INTO calculations (report_id, calc_id, metric, formula_id, result, unit, "
                   f"tool_execution_id, inputs) VALUES (?,?,?,?,?,?,?,{_json(db)}) ON CONFLICT DO NOTHING",
                   (report_id, k["calc_id"], k.get("metric"), k.get("formula_id"),
                    None if k.get("result") is None else str(k.get("result")), k.get("unit"),
                    k.get("tool_execution_id"), json.dumps(k.get("inputs"), default=str)))
    audit(db, type="report.version_recorded", organisation_id=org, report_id=report_id, case_id=case_id,
          actor=prepared_by or "creditguard",
          detail=f"{len(tools)} tool executions; execution mode {(usage or {}).get('execution_mode')}")


def record_review(db, report_id: str, kind: str, record: dict, *, organisation_id: str | None) -> None:
    """One row per approval kind and version: the UNIQUE constraint refuses a second, concurrent approval."""
    db.execute(f"INSERT INTO reviews (report_id, organisation_id, kind, reviewer, reviewer_id, prepared_by, "
               f"authenticated, record, at) VALUES (?,?,?,?,?,?,?,{_json(db)},?)",
               (report_id, organisation_id, kind, record.get("reviewer") or "", record.get("reviewer_id"),
                record.get("prepared_by"), _bool(db, record.get("authenticated")), json.dumps(record, default=str),
                record.get("at") or time.time()))
