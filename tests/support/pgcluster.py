"""A real, throwaway PostgreSQL server for the test suite.

* ``PG_TEST_URL`` set (CI: the postgres service): databases are created on that server; psycopg is required.
* otherwise, if PostgreSQL server binaries are installed (``PG_BIN`` or /usr/lib/postgresql/*/bin), a private
  cluster is initialised in a temporary directory, listening only on a Unix socket, and stopped at exit.
* otherwise ``unavailable()`` returns the reason, and the PostgreSQL tests skip with ``BLOCKED:``.

Each ``fresh_url()`` is a new, migrated database registered with ``PgDatabase``, so tests never share state.
"""
from __future__ import annotations

import atexit
import glob
import os
if os.name != 'nt':
    import pwd
import shutil
import subprocess
import tempfile
import threading
import uuid

_lock = threading.Lock()
_state: dict = {}


def _bin_dir() -> str | None:
    if os.environ.get("PG_BIN"):
        return os.environ["PG_BIN"]
    found = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    return os.path.dirname(found[-1]) if found else None


def _as_postgres(args: list[str]) -> list[str]:
    if os.geteuid() != 0:
        return args
    return ["su", "postgres", "-s", "/bin/sh", "-c", " ".join(f"'{a}'" for a in args)]


def unavailable() -> str | None:
    if os.environ.get("PG_TEST_URL"):
        try:
            import psycopg  # noqa: F401
        except ImportError:
            return "PG_TEST_URL is set but psycopg is not installed"
        return None
    if os.name == "nt":
        return "Windows requires an external PostgreSQL server (set PG_TEST_URL)"
    if not _bin_dir():
        return "no PostgreSQL server binaries (set PG_TEST_URL or PG_BIN)"
    if os.geteuid() == 0:
        try:
            pwd.getpwnam("postgres")
        except KeyError:
            return "running as root without a 'postgres' user to own the cluster"
    return None


def _start() -> dict:
    with _lock:
        if _state:
            return _state
        if os.environ.get("PG_TEST_URL"):
            _state.update(mode="url", admin=os.environ["PG_TEST_URL"])
            return _state
        if os.name == "nt":
            raise RuntimeError("Windows requires PG_TEST_URL")
        bindir, root = _bin_dir(), tempfile.mkdtemp(prefix="cgpg-")
        if os.geteuid() == 0:
            pw = pwd.getpwnam("postgres")
            os.chown(root, pw.pw_uid, pw.pw_gid)
        data, sock = f"{root}/data", root
        subprocess.run(_as_postgres([f"{bindir}/initdb", "-D", data, "-A", "trust", "-U", "cg", "-E", "UTF8"]),
                       check=True, capture_output=True)
        subprocess.run(_as_postgres([f"{bindir}/pg_ctl", "-D", data, "-w", "-l", f"{root}/server.log", "-o",
                                     f"-k {sock} -c listen_addresses= -c max_connections=200 -c fsync=off", "start"]),
                       check=True, capture_output=True)
        _state.update(mode="local", root=root, sock=sock, bindir=bindir)

        def stop():
            subprocess.run(_as_postgres([f"{bindir}/pg_ctl", "-D", data, "-m", "immediate", "stop"]),
                           capture_output=True)
            shutil.rmtree(root, ignore_errors=True)
        atexit.register(stop)
        return _state


def connect_factory(dbname: str):
    st = _start()
    if st["mode"] == "url":
        import psycopg

        base = st["admin"].rsplit("/", 1)[0]

        def connect():
            c = psycopg.connect(f"{base}/{dbname}", autocommit=True)
            from psycopg.types.string import TextLoader

            for name in ("json", "jsonb"):
                c.adapters.register_loader(name, TextLoader)
            return c
        return connect
    try:
        import psycopg  # prefer the real driver whenever it is installed

        def connect():
            c = psycopg.connect(host=st["sock"], user="cg", dbname=dbname, autocommit=True)
            from psycopg.types.string import TextLoader

            for name in ("json", "jsonb"):
                c.adapters.register_loader(name, TextLoader)
            return c
        return connect
    except ImportError:
        from . import pgwire

        return lambda: pgwire.connect(st["sock"], "cg", dbname)


def driver_name() -> str:
    try:
        import psycopg  # noqa: F401
        return "psycopg"
    except ImportError:
        return "test protocol client (tests/support/pgwire.py)"


def admin_execute(sql: str) -> None:
    connect_factory("postgres")().cursor().execute(sql)


def fresh_url(*, migrate: bool = True) -> str:
    """A new database, migrated, with its PgDatabase registered under the returned URL."""
    from creditguard.persistence.migrate import migrate as run_migrations
    from creditguard.persistence.pg import PgDatabase

    st = _start()
    name = "cg_" + uuid.uuid4().hex[:12]
    admin_execute(f"CREATE DATABASE {name}")
    url = (st["admin"].rsplit("/", 1)[0] + f"/{name}") if st["mode"] == "url" else \
        f"postgresql://cg@localhost/{name}?host={st['sock']}"
    db = PgDatabase.for_url(url, connect=connect_factory(name), auto_migrate=migrate)
    _created.append((url, name, db))
    if migrate:
        run_migrations(db)
    return url


_created: list = []
_by_key: dict[str, str] = {}


def url_for(key: str) -> str:
    """The same database for the same key (a test's tmp_path) until cleanup()."""
    if key not in _by_key:
        _by_key[key] = fresh_url()
    return _by_key[key]


def cleanup() -> None:
    """Close every connection of the databases created since the last cleanup, then drop them."""
    from creditguard.persistence import pg

    _by_key.clear()
    while _created:
        url, name, db = _created.pop()
        db.close_all()
        with pg._registry_lock:
            pg._registry.pop(url, None)
        try:
            admin_execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        except Exception:  # noqa: BLE001 - best effort; the cluster is discarded at exit
            pass


def socket_dir() -> str | None:
    return _start().get("sock")
