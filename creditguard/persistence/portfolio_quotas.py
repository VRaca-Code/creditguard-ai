"""Persistent public portfolio execution allowances."""
from datetime import datetime, timezone
import time


class PortfolioQuotaExceeded(Exception):
    """Execution or model request allowance exhausted."""


class PortfolioQuotaStore:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def _positive(value):
        if type(value) is not int or value < 1:
            raise ValueError("Quota limits must be positive integers")

    def admit(self, thread_id, *, daily_limit, concurrent_limit):
        self._positive(daily_limit)
        self._positive(concurrent_limit)

        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("A thread identifier is required")

        with self.db.tx():
            now = time.time()
            day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()

            existing = self.db.execute(
                "SELECT thread_id FROM portfolio_executions WHERE thread_id=?",
                (thread_id,),
            ).fetchone()

            if existing is not None:
                raise PortfolioQuotaExceeded("Execution already admitted")

            daily = self.db.execute(
                "SELECT COUNT(*) AS n FROM portfolio_executions WHERE utc_day=?",
                (day,),
            ).fetchone()["n"]

            if daily >= daily_limit:
                raise PortfolioQuotaExceeded("Daily execution quota exhausted")

            active = self.db.execute(
                "SELECT COUNT(*) AS n FROM portfolio_executions "
                "WHERE finished_at IS NULL"
            ).fetchone()["n"]

            if active >= concurrent_limit:
                raise PortfolioQuotaExceeded("Concurrent execution quota exhausted")

            self.db.execute(
                "INSERT INTO portfolio_executions "
                "(thread_id, utc_day, started_at, llm_attempts) VALUES (?,?,?,0)",
                (thread_id, day, now),
            )

    def reserve_attempt(self, thread_id, *, attempt_limit):
        self._positive(attempt_limit)

        with self.db.tx():
            result = self.db.execute(
                "UPDATE portfolio_executions "
                "SET llm_attempts=llm_attempts+1 "
                "WHERE thread_id=? AND finished_at IS NULL "
                "AND llm_attempts < ?",
                (thread_id, attempt_limit),
            )

            if result.rowcount != 1:
                raise PortfolioQuotaExceeded(
                    "Model request quota exhausted or execution inactive"
                )

    def finish(self, thread_id):
        with self.db.tx():
            self.db.execute(
                "UPDATE portfolio_executions SET finished_at="
                "CASE WHEN started_at > ? THEN started_at ELSE ? END "
                "WHERE thread_id=? AND finished_at IS NULL",
                (now := time.time(), now, thread_id),
            )

    def execution(self, thread_id):
        row = self.db.execute(
            "SELECT * FROM portfolio_executions WHERE thread_id=?",
            (thread_id,),
        ).fetchone()
        return dict(row) if row is not None else None
