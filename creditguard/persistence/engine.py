"""SQLAlchemy engine and the pooled DB-API connections ``PgDatabase`` runs on (psycopg 3).

IMPLEMENTED BUT UNVERIFIED in the build environment (SQLAlchemy and psycopg could not be installed there). The SQL
that runs on these connections is verified against a real PostgreSQL 16 server by ``tests/postgres``.
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=8)
def engine(url: str):
    from sqlalchemy import create_engine

    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20, pool_recycle=1800, future=True)


def connector(url: str):
    """A factory of pooled psycopg connections in autocommit mode (``PgDatabase`` issues BEGIN/COMMIT itself).

    json/jsonb values are returned as text, like every other column the service reads, so the canonical JSON the
    service hashed is what it reads back."""
    eng = engine(url)

    def connect():
        import psycopg
        from psycopg.types.string import TextLoader

        raw = eng.raw_connection()  # pooled; returned to the pool on close()
        pg = raw.driver_connection
        pg.autocommit = True
        for name in ("json", "jsonb"):
            pg.adapters.register_loader(name, TextLoader)
        assert isinstance(pg, psycopg.Connection)
        return raw

    return connect
