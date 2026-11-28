"""SQLite connection management (Phase 2.2, 3.3).

The previous code shared one ``sqlite3`` connection between threads (``check_same_thread=False``) and read without
the lock, so a read on one thread could consume the cursor of a write on another. That produced the intermittent
``IndexError``/``KeyError`` and ``sqlite3.InterfaceError`` seen in test_6_5.

Now:
  * every thread gets its own connection (``threading.local``); no connection or cursor is ever shared
  * the database runs in WAL mode, so readers see a consistent snapshot while one writer commits
  * every write runs in ``tx()``: a process-wide lock per database file plus ``BEGIN IMMEDIATE``, which also
    serialises writers in other processes (busy timeout 10 s)
  * multi-statement reads run in ``read()``: one deferred transaction, so they see one snapshot
  * ``tx()`` and ``read()`` nest: inside a transaction they reuse it

SQLite is the development store. PostgreSQL is the primary business database: ``open_database`` returns a
``creditguard.persistence.pg.PgDatabase`` (same interface) for a ``postgresql://`` URL.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

_registry: dict[str, "Database"] = {}
_registry_lock = threading.Lock()


def is_postgres_url(value: str) -> bool:
    return value.startswith(("postgresql://", "postgres://", "postgresql+psycopg://"))


def open_database(path_or_url: str):
    """The business database: PostgreSQL for a URL, SQLite for a file path."""
    if is_postgres_url(path_or_url):
        import os

        from .persistence.pg import PgDatabase

        return PgDatabase.for_url(path_or_url, auto_migrate=os.environ.get("CREDITGUARD_AUTO_MIGRATE") == "1")
    return Database.for_path(path_or_url)


class Database:
    dialect = "sqlite"

    def __init__(self, path: str) -> None:
        self.path = path
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._all: list[sqlite3.Connection] = []
        self._all_lock = threading.Lock()
        with self.tx():
            pass  # create the file and set WAL once

    @classmethod
    def for_path(cls, path: str) -> "Database":
        """One Database (one write lock) per file in this process, shared by every service and registry."""
        import os

        if path != ":memory:":
            path = os.path.realpath(path)  # one lock per file, however the path is written
        with _registry_lock:
            db = _registry.get(path)
            if db is None:
                db = _registry[path] = cls(path)
            return db

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, isolation_level=None, timeout=10)  # check_same_thread stays True
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA busy_timeout = 10000")
            c.execute("PRAGMA journal_mode = WAL")
            c.execute("PRAGMA foreign_keys = ON")
            self._local.conn = c
            with self._all_lock:
                self._all.append(c)
        return c

    def execute(self, sql: str, params=()):
        return self.conn.execute(sql, params)

    def ensure_schema(self, sql: str) -> None:
        self.executescript(sql)

    def executescript(self, sql: str):
        with self.tx():
            for stmt in [s for s in sql.split(";") if s.strip()]:
                self.conn.execute(stmt)

    @contextmanager
    def tx(self):
        """A write transaction. Nested calls on the same thread join the outer transaction."""
        c = self.conn
        if getattr(self._local, "depth", 0):
            self._local.depth += 1
            try:
                yield c
            finally:
                self._local.depth -= 1
            return
        with self._write_lock:
            c.execute("BEGIN IMMEDIATE")
            self._local.depth = 1
            try:
                yield c
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
            finally:
                self._local.depth = 0

    @contextmanager
    def read(self):
        """A read snapshot. Inside a write transaction it simply reads within it."""
        c = self.conn
        if c.in_transaction:
            yield c
            return
        c.execute("BEGIN")
        try:
            yield c
        finally:
            c.execute("COMMIT")

    def close_all(self) -> None:
        with self._all_lock:
            for c in self._all:
                try:
                    c.close()
                except sqlite3.ProgrammingError:  # closed from another thread is refused; it closes on exit
                    pass
            self._all.clear()
