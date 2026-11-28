"""Subprocess helper for multi-process PostgreSQL tests: a separate process with its own connections."""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]


def database(url, sock, dbname):
    from creditguard.persistence.pg import PgDatabase

    try:
        import psycopg  # noqa: F401
        connect = None if not sock else (lambda: __import__("psycopg").connect(host=sock, user="cg", dbname=dbname,
                                                                                autocommit=True))
    except ImportError:
        from support import pgwire
        connect = lambda: pgwire.connect(sock, "cg", dbname)  # noqa: E731
    return PgDatabase.for_url(url, connect=connect)


def main():
    cmd, url, sock, dbname, *rest = sys.argv[1:]
    db = database(url, sock, dbname)
    if cmd == "approve":
        from creditguard.config import Settings
        from creditguard.service import ReviewError, UnderwritingService

        rid, reviewer_id, start_at = rest
        svc = UnderwritingService(Settings(db_path=url, validator_mode="not_performed", app_env="development"))
        while time.time() < float(start_at):
            time.sleep(0.001)
        try:
            svc.approve_standalone(rid, reviewer_id, acknowledge_not_validated=True, authenticated=True,
                                   reviewer_id=reviewer_id)
            print(json.dumps({"ok": True}))
        except ReviewError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
    elif cmd == "hang_in_tx":
        with db.tx():
            db.execute("INSERT INTO audit_events (type, detail, at) VALUES (?,?,?)", ("crash.test", "uncommitted", 1.0))
            print("in-transaction", flush=True)
            time.sleep(60)


if __name__ == "__main__":
    main()
