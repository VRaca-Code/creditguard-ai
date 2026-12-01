"""Apply the SQL migrations in order and record them (``creditguard_schema_version``).

Alembic (``migrations/``) runs the same SQL files, so a database migrated either way has the same schema. This
runner exists for development, the test suite and environments without Alembic.

    python -m creditguard.persistence.migrate postgresql://user@host/db [--with-pgvector]
"""
from __future__ import annotations

import sys
from pathlib import Path

SQL_DIR = Path(__file__).with_name("sql")
CORE = ("0001_core", "0003_portfolio_quotas")
VECTOR = ("0002_pgvector",)


def sql_for(version: str) -> str:
    return (SQL_DIR / f"{version}.sql").read_text()


def applied(db) -> set[str]:
    try:
        return {r["version"] for r in db.execute("SELECT version FROM creditguard_schema_version").fetchall()}
    except Exception:  # noqa: BLE001 - table missing: nothing applied (the failed statement left no transaction)
        return set()


def migrate(db, *, with_pgvector: bool = False) -> list[str]:
    done, ran = applied(db), []
    for v in sorted(CORE + (VECTOR if with_pgvector else ())):
        if v in done:
            continue
        with db.tx():
            db._raw(sql_for(v))
            db.execute("INSERT INTO creditguard_schema_version (version) VALUES (?) ON CONFLICT DO NOTHING", (v,))
        ran.append(v)
    return ran


def pgvector_available(db) -> bool:
    return bool(db.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone())


if __name__ == "__main__":  # pragma: no cover - CLI
    from .pg import PgDatabase

    url = sys.argv[1]
    print(migrate(PgDatabase(url), with_pgvector="--with-pgvector" in sys.argv))
