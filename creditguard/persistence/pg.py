"""PostgreSQL business database with the same interface as ``creditguard.db.Database``.

The service layer issues portable SQL with ``?`` placeholders through ``execute``, ``tx()`` and ``read()``. This
class runs the same calls on PostgreSQL:

* one DB-API connection per thread, in autocommit mode, with explicit ``BEGIN``/``COMMIT``
* ``tx()`` is a write transaction that first takes a transaction-scoped advisory lock. Writers are serialised
  across threads, processes and hosts, exactly like ``BEGIN IMMEDIATE`` on SQLite, so the service's
  read-check-write transitions (state machine, approvals, version chains) can never interleave
* ``read()`` is a ``REPEATABLE READ READ ONLY`` snapshot
* placeholders are translated to the driver's ``format`` style (``%s``; a literal ``%`` becomes ``%%``)
* rows behave like ``sqlite3.Row``: access by column name or by position, and ``dict(row)``

The connection factory is injected. Production uses SQLAlchemy's pooled psycopg connections
(``engine.connector``). The test suite uses psycopg when it is installed, otherwise a test-only protocol client.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Callable

WRITE_LOCK_KEY = 0x43474149  # "CGAI": the advisory lock that serialises CreditGuard writers
_registry: dict[str, "PgDatabase"] = {}
_registry_lock = threading.Lock()


def to_format(sql: str) -> str:
    """``?`` placeholders (outside quoted literals) to ``%s``; every literal ``%`` to ``%%``."""
    out, q = [], None
    for ch in sql:
        if q:
            out.append("%%" if ch == "%" else ch)
            if ch == q:
                q = None
        elif ch in ("'", '"'):
            q = ch
            out.append(ch)
        elif ch == "?":
            out.append("%s")
        elif ch == "%":
            out.append("%%")
        else:
            out.append(ch)
    return "".join(out)


class Row(dict):
    """A mapping row that also answers ``row[0]`` like ``sqlite3.Row``."""

    def __init__(self, cols: list[str], values):
        super().__init__(zip(cols, values))
        self._values = tuple(values)

    def __getitem__(self, k):
        return self._values[k] if isinstance(k, int) else super().__getitem__(k)

    def keys(self):  # noqa: D401 - same order as the SELECT list
        return list(super().keys())

    def __iter__(self):  # like sqlite3.Row: iterating a row yields its values; dict(row) still works via keys()
        return iter(self._values)


class Result:
    def __init__(self, cur):
        self._cur = cur
        self.rowcount = cur.rowcount
        self._cols = [d[0] for d in cur.description] if cur.description else None

    def fetchone(self):
        if self._cols is None:
            return None
        r = self._cur.fetchone()
        return None if r is None else Row(self._cols, r)

    def fetchall(self):
        return [] if self._cols is None else [Row(self._cols, r) for r in self._cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class PgDatabase:
    dialect = "postgresql"

    def __init__(self, url: str, connect: Callable | None = None, auto_migrate: bool = False) -> None:
        self.url = url
        self.auto_migrate = auto_migrate
        if connect is None:
            from .engine import connector

            connect = connector(url)
        self._connect = connect
        self._local = threading.local()
        self._all: list = []
        self._all_lock = threading.Lock()

    @classmethod
    def for_url(cls, url: str, **kw) -> "PgDatabase":
        with _registry_lock:
            db = _registry.get(url)
            if db is None:
                db = _registry[url] = cls(url, **kw)
            return db

    @property
    def conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._local.conn = self._connect()
            self._local.depth = 0
            with self._all_lock:
                self._all.append(c)
        return c

    def execute(self, sql: str, params=()) -> Result:
        cur = self.conn.cursor()
        if params:
            cur.execute(to_format(sql), tuple(params))
        else:  # no parameters: the driver sends the text as is (psycopg does not parse % then)
            cur.execute(sql)
        return Result(cur)

    def _raw(self, sql: str) -> None:
        self.conn.cursor().execute(sql)

    @contextmanager
    def tx(self):
        """A serialised write transaction. Nested calls on the same thread join the outer transaction."""
        self.conn  # noqa: B018 - open the thread's connection
        if self._local.depth:
            self._local.depth += 1
            try:
                yield self
            finally:
                self._local.depth -= 1
            return
        self._raw("BEGIN ISOLATION LEVEL READ COMMITTED")
        self._local.depth = 1
        try:
            self._raw(f"SELECT pg_advisory_xact_lock({WRITE_LOCK_KEY})")
            yield self
            self._raw("COMMIT")
        except BaseException:
            try:
                self._raw("ROLLBACK")
            finally:
                self._local.depth = 0
            raise
        self._local.depth = 0

    @contextmanager
    def read(self):
        """One consistent snapshot for a multi-statement read; inside a write transaction it reads within it."""
        self.conn  # noqa: B018
        if self._local.depth:
            yield self
            return
        self._raw("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        self._local.depth = 1
        try:
            yield self
        finally:
            self._local.depth = 0
            self._raw("COMMIT")

    def ensure_schema(self, _sqlite_ddl: str | None = None) -> None:
        """The schema comes from migrations, never from the SQLite DDL. Refuse to run on an unmigrated database
        unless ``auto_migrate`` (development and tests) is set."""
        from .migrate import applied, migrate

        if self.auto_migrate:
            migrate(self)
        elif "0001_core" not in applied(self):
            raise RuntimeError("the PostgreSQL schema is not migrated: run `alembic upgrade head` "
                               "(or `python -m creditguard.persistence.migrate`)")

    def executescript(self, sql: str) -> None:
        """Run a multi-statement SQL script in one transaction (used by the migration runner)."""
        with self.tx():
            self._raw(sql)

    def close_all(self) -> None:
        with self._all_lock:
            for c in self._all:
                try:
                    c.close()
                except Exception:  # noqa: BLE001 - closing is best effort
                    pass
            self._all.clear()
        self._local = threading.local()
