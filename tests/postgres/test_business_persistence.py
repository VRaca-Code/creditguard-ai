"""PostgreSQL business persistence, against a real PostgreSQL server (tests/support/pgcluster.py).

The whole existing suite also runs on PostgreSQL with CREDITGUARD_TEST_BACKEND=postgres. These tests add what is
specific to PostgreSQL: migrations, normalised rows, database constraints, multi-process concurrency, crash
atomicity, retrieval and the SQLAlchemy model / catalogue match.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from creditguard.config import Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.persistence import retrieval
from creditguard.persistence.embeddings import HashingEmbedder
from creditguard.persistence.migrate import applied, migrate, pgvector_available
from creditguard.persistence.pg import PgDatabase
from creditguard.service import ReviewError, UnderwritingService

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
ROOT = Path(__file__).resolve().parents[2]
CHILD = Path(__file__).with_name("_child.py")


def svc(url, **kw):
    return UnderwritingService(Settings(**{"db_path": url, "validator_mode": "not_performed",
                                           "app_env": "development", **kw}))


def child_args(url):
    u = urlparse(url)
    return [url, parse_qs(u.query).get("host", [""])[0], u.path.lstrip("/")]


def test_migrations_apply_once_and_are_recorded(pg_url):
    db = PgDatabase.for_url(pg_url)
    assert "0001_core" in applied(db)
    assert "0003_portfolio_quotas" in applied(db)
    assert migrate(db) == []  # idempotent
    tables = {r["table_name"] for r in db.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public'").fetchall()}
    assert {"reports", "credit_cases", "documents", "document_chunks", "agent_executions", "tool_executions",
            "claims", "calculations", "reviews", "audit_events", "workflow_runs", "workflow_stage_outputs"} <= tables
    idx = {r["indexname"] for r in db.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public'")}
    assert {"reports_org_created", "chunks_tsv", "chunks_trgm", "chunks_filter", "audit_org_at"} <= idx


def test_pgvector_migration(pg_url):
    db = PgDatabase.for_url(pg_url)
    if not pgvector_available(db):
        pytest.skip("BLOCKED: the pgvector extension is not installed on this PostgreSQL server "
                    "(use the pgvector/pgvector image; CI does)")
    assert migrate(db, with_pgvector=True) == ["0002_pgvector"]
    s = svc(pg_url)
    s.assess(ATLAS_TASK, DOCS)
    out = retrieval.search(s.db, s.s.organisation_id, "debt service coverage", mode="semantic", k=3)
    assert out["methods"]["semantic"] == "pgvector" and out["hits"]


def test_unmigrated_database_is_refused(pg_url):
    from support.pgcluster import fresh_url

    url = fresh_url(migrate=False)
    with pytest.raises(RuntimeError, match="not migrated"):
        svc(url)


def test_assessment_persists_every_business_record(pg_url):
    s = svc(pg_url)
    r = s.assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")["report"]
    rid, pkg, db = r["report_id"], r["package"], s.db
    n = lambda sql, *a: db.execute(sql, a).fetchone()[0]  # noqa: E731
    assert n("SELECT count(*) FROM claims WHERE report_id=?", rid) == len(pkg["claims"])
    assert n("SELECT count(*) FROM calculations WHERE report_id=?", rid) == len(pkg["calculations"])
    assert n("SELECT count(*) FROM tool_executions WHERE report_id=?", rid) == len(pkg["tool_executions"])
    assert n("SELECT count(*) FROM agent_executions WHERE report_id=?", rid) == 6
    assert n("SELECT count(*) FROM documents") == len(pkg["documents"])
    assert n("SELECT count(*) FROM document_chunks") > len(pkg["documents"])
    assert db.execute("SELECT latest_report_id FROM credit_cases WHERE case_id=?",
                      (pkg["case_id"],)).fetchone()[0] == rid
    dscr = db.execute("SELECT result, tool_execution_id FROM calculations WHERE report_id=? AND metric='dscr'",
                      (rid,)).fetchone()
    assert str(dscr["result"]) == "1.25"
    te = db.execute("SELECT status, started_at <= completed_at AS ordered, duration_ms FROM tool_executions "
                    "WHERE report_id=? AND execution_id=?", (rid, dscr["tool_execution_id"])).fetchone()
    assert te["status"] == "succeeded" and te["ordered"] is True and te["duration_ms"] >= 0
    claim = db.execute("SELECT document_id, page, excerpt FROM claims WHERE report_id=? AND field='cfads'",
                       (rid,)).fetchone()
    assert claim["excerpt"] in db.execute("SELECT content FROM documents WHERE document_id=?",
                                          (claim["document_id"],)).fetchone()[0]
    s.add_commentary(rid, "Dana", "Please provide the FY2026 budget.", True, kind="information_request")
    s.approve_standalone(rid, "Dana", acknowledge_not_validated=True, authenticated=True, reviewer_id="u-reviewer")
    rv = db.execute("SELECT kind, reviewer_id, prepared_by, authenticated FROM reviews WHERE report_id=?",
                    (rid,)).fetchall()
    assert [tuple(x) for x in rv] == [("standalone_approval", "u-reviewer", "u-analyst", True)]
    types = [x[0] for x in db.execute("SELECT type FROM audit_events WHERE report_id=? ORDER BY event_id", (rid,))]
    assert types[0] == "report.version_recorded" and types[-1] == "report.state"
    assert svc(pg_url).get(rid)["state"] == "STANDALONE_APPROVED"  # a new service sees the committed state


def test_database_constraints_hold_even_without_the_service(pg_url):
    s = svc(pg_url)
    rid = s.assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")["report"]["report_id"]
    db = s.db
    bad = [
        ("UPDATE reports SET released=1 WHERE report_id=?", (rid,)),  # a standalone report is never released
        ("UPDATE reports SET state='APPROVED_BY_MAGIC' WHERE report_id=?", (rid,)),
        ("INSERT INTO reviews (report_id, kind, reviewer, reviewer_id, prepared_by, authenticated, record, at) "
         "VALUES (?,'standalone_approval','x','u-analyst','u-analyst',true,'{}',1)", (rid,)),  # same person
        ("INSERT INTO report_commentary (report_id, author, authenticated, text, at, kind) "
         "VALUES (?,'x',1,'t',1,'approval')", (rid,)),
    ]
    for sql, args in bad:
        with pytest.raises(Exception) as exc:
            with db.tx():
                db.execute(sql, args)
        assert getattr(exc.value, "sqlstate", None) or "violates" in str(exc.value)
    assert s.get(rid)["state"] == "STANDALONE_REVIEW" and not s.get(rid)["released"]


def test_organisations_are_isolated(pg_url):
    s = svc(pg_url)
    rid = s.assess(ATLAS_TASK, DOCS, organisation_id="org-a")["report"]["report_id"]
    assert s.get(rid, org="org-b") is None and s.list(org="org-b") == []
    assert [x["report_id"] for x in s.list(org="org-a")] == [rid]
    assert retrieval.search(s.db, "org-b", "EBITDA")["hits"] == []
    assert retrieval.search(s.db, "org-a", "EBITDA")["hits"]


def test_concurrent_approvals_from_separate_processes_succeed_exactly_once(pg_url):
    rid = svc(pg_url).assess(ATLAS_TASK, DOCS, prepared_by="u-analyst")["report"]["report_id"]
    start = time.time() + 2.0
    procs = [subprocess.Popen([sys.executable, str(CHILD), "approve", *child_args(pg_url), rid, f"u-rev-{i}",
                               str(start)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for i in range(6)]
    results = []
    for p in procs:
        out, err = p.communicate(timeout=60)
        assert p.returncode == 0, err
        results.append(json.loads(out.strip().splitlines()[-1]))
    assert sum(r["ok"] for r in results) == 1, results
    assert all("STANDALONE_APPROVED" in r["error"] for r in results if not r["ok"])
    db = PgDatabase.for_url(pg_url)
    assert db.execute("SELECT count(*) FROM reviews WHERE report_id=?", (rid,)).fetchone()[0] == 1


def test_a_process_killed_mid_transaction_leaves_nothing_behind(pg_url):
    p = subprocess.Popen([sys.executable, str(CHILD), "hang_in_tx", *child_args(pg_url)], stdout=subprocess.PIPE,
                         text=True)
    assert p.stdout.readline().strip() == "in-transaction"
    p.kill()
    p.wait(timeout=10)
    db = PgDatabase.for_url(pg_url)
    for _ in range(50):  # the server notices the dead client and rolls back; the write lock is released
        if not db.execute("SELECT 1 FROM pg_stat_activity WHERE state LIKE 'idle in transaction%%'").fetchone():
            break
        time.sleep(0.1)
    assert db.execute("SELECT count(*) FROM audit_events WHERE type='crash.test'").fetchone()[0] == 0
    s = svc(pg_url)
    assert s.assess(ATLAS_TASK, DOCS)["report"]["state"] == "STANDALONE_REVIEW"  # the lock is free again


def test_keyword_and_metadata_retrieval(pg_url):
    s = svc(pg_url)
    s.assess(ATLAS_TASK, DOCS)
    org = s.s.organisation_id
    out = retrieval.search(s.db, org, "cash flow available for debt service", mode="keyword", k=3)
    assert out["methods"]["keyword"] == "postgres-fts+trigram"
    assert out["hits"][0]["document_id"] == "atlas-cf-2025" and out["hits"][0]["page"] >= 1
    only = retrieval.search(s.db, org, "EBITDA", mode="keyword", document_id="atlas-fs-2025")
    assert only["hits"] and {h["document_id"] for h in only["hits"]} == {"atlas-fs-2025"}
    assert retrieval.search(s.db, org, "ebitd", mode="keyword")["hits"]  # trigram: partial term
    assert retrieval.search(s.db, org, "EBITDA", mode="keyword", period="FY1999")["hits"] == []


def test_semantic_retrieval_reports_honestly_when_pgvector_is_missing(pg_url):
    s = svc(pg_url)
    s.assess(ATLAS_TASK, DOCS)
    if has := retrieval.has_vector_column(s.db):
        assert has
        return
    out = retrieval.search(s.db, s.s.organisation_id, "total debt", mode="hybrid")
    assert out["methods"]["semantic"].startswith("unavailable: the pgvector extension is not installed")
    assert out["hits"]  # the keyword half still answers


def _assert_models_match_catalogue(db, *, with_pgvector):
    from creditguard.persistence.models import metadata

    live = {}
    for r in db.execute(
        "SELECT table_name, column_name "
        "FROM information_schema.columns "
        "WHERE table_schema='public'"
    ):
        live.setdefault(r["table_name"], set()).add(r["column_name"])

    models = {
        name: set(table.columns.keys())
        for name, table in metadata.tables.items()
    }

    if not with_pgvector:
        models["document_chunks"] -= {"embedding", "embedding_model"}

    assert set(models) == set(live)

    for name, columns in models.items():
        assert columns == live[name], name


def test_sqlalchemy_models_match_the_migrated_catalogue(pg_url):
    db = PgDatabase.for_url(pg_url)
    _assert_models_match_catalogue(db, with_pgvector=False)


def test_sqlalchemy_models_match_pgvector_catalogue(pg_url):
    db = PgDatabase.for_url(pg_url)

    if not pgvector_available(db):
        if os.environ.get("CREDITGUARD_REQUIRE_POSTGRES") == "1":
            pytest.fail("Required pgvector extension is unavailable")
        pytest.skip("BLOCKED: pgvector extension unavailable")

    migrate(db, with_pgvector=True)
    _assert_models_match_catalogue(db, with_pgvector=True)

    from creditguard.persistence.models import document_chunks

    assert document_chunks.c.embedding.type.dim == 384
    assert "chunks_embedding_hnsw" in {
        index.name for index in document_chunks.indexes
    }


def test_portfolio_postgres_concurrency(pg_url):
    from concurrent.futures import ThreadPoolExecutor
    from creditguard.persistence.portfolio_quotas import (
        PortfolioQuotaExceeded,
        PortfolioQuotaStore,
    )

    db = PgDatabase.for_url(pg_url)
    store = PortfolioQuotaStore(db)

    def admit(i):
        local = PortfolioQuotaStore(PgDatabase.for_url(pg_url))
        thread = f"portfolio-test-{i}"
        try:
            local.admit(
                thread, daily_limit=20, concurrent_limit=1
            )
            return thread
        except PortfolioQuotaExceeded:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(admit, range(16)))

    admitted = [r for r in results if r is not None]
    assert len(admitted) == 1
    thread = admitted[0]

    def reserve(i):
        local = PortfolioQuotaStore(PgDatabase.for_url(pg_url))
        try:
            local.reserve_attempt(thread, attempt_limit=3)
            return True
        except PortfolioQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(reserve, range(16)))

    assert sum(results) == 3
    assert store.execution(thread)["llm_attempts"] == 3
    store.finish(thread)
    assert store.execution(thread)["finished_at"] is not None
