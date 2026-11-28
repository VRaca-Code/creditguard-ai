"""Evidence retrieval over stored document chunks: metadata filters, keyword retrieval and semantic retrieval.

Every query is scoped to one organisation and can be narrowed by case, document and period. Results always carry
the document id, page and chunk text, so a hit can be cited.

* keyword: PostgreSQL full-text search (any-term ``to_tsquery`` ranked by ``ts_rank_cd``) blended with trigram
  word similarity (``pg_trgm``), so exact figure labels and partial terms both rank. SQLite: term overlap in Python.
* semantic: pgvector cosine distance (``<=>``, HNSW index) when the vector column exists (migration 0002).
  Without pgvector (SQLite, or PostgreSQL without the extension) embeddings are stored as JSON and the cosine is
  computed in Python over the filtered rows.
* hybrid (default): reciprocal-rank fusion of both lists.

Each response states which methods ran (``methods``), so a semantic result is never claimed when it did not run.
"""
from __future__ import annotations

import json
import re

from .embeddings import HashingEmbedder, cosine, vector_literal

RRF_K = 60


def has_vector_column(db) -> bool:
    if db.dialect != "postgresql":
        return False
    cache = getattr(db, "_cg_has_vector", None)
    if cache is None:
        cache = bool(db.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'document_chunks' "
            "AND column_name = 'embedding'").fetchone())
        db._cg_has_vector = cache
    return cache


def embed_document(db, organisation_id: str, sha256: str, embedder) -> int:
    rows = db.execute("SELECT chunk_no, content FROM document_chunks WHERE organisation_id=? AND sha256=? "
                      "ORDER BY chunk_no", (organisation_id, sha256)).fetchall()
    vecs = embedder.embed_many([r["content"] for r in rows])
    pg_vector = has_vector_column(db)
    if db.dialect == "postgresql" and not pg_vector:
        return 0  # no vector column: semantic retrieval is unavailable and is reported as such
    for r, v in zip(rows, vecs):
        val, cast = (vector_literal(v), "CAST(? AS vector)") if pg_vector else (json.dumps(v), "?")
        db.execute(f"UPDATE document_chunks SET embedding = {cast}, embedding_model = ? "
                   f"WHERE organisation_id=? AND sha256=? AND chunk_no=?",
                   (val, embedder.name, organisation_id, sha256, r["chunk_no"]))
    return len(rows)


def _filters(organisation_id, case_id, document_id, period) -> tuple[str, list]:
    where, args = ["organisation_id = ?"], [organisation_id]
    for col, val in (("case_id", case_id), ("document_id", document_id), ("period", period)):
        if val is not None:
            where.append(f"{col} = ?")
            args.append(val)
    return " AND ".join(where), args


def _hit(r, **scores) -> dict:
    return {"document_id": r["document_id"], "sha256": r["sha256"], "chunk_no": r["chunk_no"], "page": r["page"],
            "period": r["period"], "case_id": r["case_id"], "content": r["content"], **scores}


COLS = "sha256, chunk_no, document_id, case_id, period, page, content"


def keyword_search(db, organisation_id: str, query: str, *, case_id=None, document_id=None, period=None,
                   k: int = 8) -> list[dict]:
    where, args = _filters(organisation_id, case_id, document_id, period)
    if db.dialect == "postgresql":
        terms = re.findall(r"[a-z0-9]+", query.lower())
        if not terms:
            return []
        tsq = " | ".join(dict.fromkeys(terms))  # any term matches; ts_rank_cd rewards chunks matching more terms
        sql = (f"SELECT {COLS}, ts_rank_cd(tsv, to_tsquery('english', ?), 32) AS fts, "
               f"word_similarity(?, content) AS trgm FROM document_chunks WHERE {where} "
               f"AND (tsv @@ to_tsquery('english', ?) OR ? <% content) "
               f"ORDER BY ts_rank_cd(tsv, to_tsquery('english', ?), 32) + word_similarity(?, content) DESC, "
               f"document_id, chunk_no LIMIT ?")
        rows = db.execute(sql, (tsq, query, *args, tsq, query, tsq, query, k)).fetchall()
        return [_hit(r, keyword_score=round(float(r["fts"]) + float(r["trgm"]), 6)) for r in rows]
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    rows = db.execute(f"SELECT {COLS} FROM document_chunks WHERE {where}", tuple(args)).fetchall()
    scored = []
    for r in rows:
        words = re.findall(r"[a-z0-9]+", r["content"].lower())
        s = sum(words.count(t) for t in terms) / (len(words) or 1) if terms else 0
        if s > 0:
            scored.append((s, r))
    scored.sort(key=lambda x: (-x[0], x[1]["document_id"], x[1]["chunk_no"]))
    return [_hit(r, keyword_score=round(s, 6)) for s, r in scored[:k]]


def semantic_search(db, organisation_id: str, query: str, *, embedder=None, case_id=None, document_id=None,
                    period=None, k: int = 8) -> tuple[list[dict], str]:
    """(hits, method). method is ``pgvector``, ``python-cosine`` or ``unavailable: <reason>``."""
    embedder = embedder or HashingEmbedder()
    q = embedder.embed(query)
    where, args = _filters(organisation_id, case_id, document_id, period)
    if db.dialect == "postgresql":
        if not has_vector_column(db):
            return [], "unavailable: the pgvector extension is not installed (migration 0002 not applied)"
        rows = db.execute(f"SELECT {COLS}, 1 - (embedding <=> CAST(? AS vector)) AS sim FROM document_chunks "
                          f"WHERE {where} AND embedding IS NOT NULL AND embedding_model = ? "
                          f"ORDER BY embedding <=> CAST(? AS vector) LIMIT ?",
                          (vector_literal(q), *args, embedder.name, vector_literal(q), k)).fetchall()
        return [_hit(r, semantic_score=round(float(r["sim"]), 6)) for r in rows], "pgvector"
    rows = db.execute(f"SELECT {COLS}, embedding FROM document_chunks WHERE {where} AND embedding IS NOT NULL "
                      f"AND embedding_model = ?", (*args, embedder.name)).fetchall()
    scored = sorted(((cosine(q, json.loads(r["embedding"])), r) for r in rows),
                    key=lambda x: (-x[0], x[1]["document_id"], x[1]["chunk_no"]))
    return [_hit(r, semantic_score=round(s, 6)) for s, r in scored[:k]], "python-cosine"


def search(db, organisation_id: str, query: str, *, mode: str = "hybrid", embedder=None, k: int = 8,
           **filters) -> dict:
    if mode not in ("keyword", "semantic", "hybrid"):
        raise ValueError("mode must be keyword, semantic or hybrid")
    methods, kw, sem = {}, [], []
    if mode in ("keyword", "hybrid"):
        kw = keyword_search(db, organisation_id, query, k=k * 2, **filters)
        methods["keyword"] = "postgres-fts+trigram" if db.dialect == "postgresql" else "sqlite-term-overlap"
    if mode in ("semantic", "hybrid"):
        sem, methods["semantic"] = semantic_search(db, organisation_id, query, embedder=embedder, k=k * 2, **filters)
    fused: dict[tuple, dict] = {}
    for lst, key in ((kw, "keyword_rank"), (sem, "semantic_rank")):
        for rank, h in enumerate(lst, 1):
            ident = (h["sha256"], h["chunk_no"])
            cur = fused.setdefault(ident, {**h, "score": 0.0})
            cur.update({k2: v for k2, v in h.items() if k2.endswith("_score")})
            cur[key] = rank
            cur["score"] += 1.0 / (RRF_K + rank)
    hits = sorted(fused.values(), key=lambda h: (-h["score"], h["document_id"], h["chunk_no"]))[:k]
    for h in hits:
        h["score"] = round(h["score"], 6)
    return {"query": query, "mode": mode, "methods": methods, "filters": {k2: v for k2, v in filters.items() if v},
            "hits": hits}
