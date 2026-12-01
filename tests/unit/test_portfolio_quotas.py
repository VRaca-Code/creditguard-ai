"""Persistent portfolio quota regression tests."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from creditguard.db import open_database
from creditguard.persistence.projection import SQLITE_DDL
from creditguard.persistence.portfolio_quotas import (
    PortfolioQuotaExceeded,
    PortfolioQuotaStore,
)


@pytest.fixture
def store(tmp_path):
    db = open_database(str(tmp_path / "quotas.sqlite"))
    db.executescript(SQLITE_DDL)
    return PortfolioQuotaStore(db)


def admit(store, thread):
    store.admit(thread, daily_limit=2, concurrent_limit=1)


def test_daily_limit_and_no_refund(store):
    admit(store, "a")
    store.finish("a")
    admit(store, "b")
    store.finish("b")
    with pytest.raises(PortfolioQuotaExceeded):
        admit(store, "c")


def test_concurrent_limit(store):
    admit(store, "a")
    with pytest.raises(PortfolioQuotaExceeded):
        admit(store, "b")
    assert store.execution("b") is None
    store.finish("a")
    admit(store, "b")


def test_duplicate_admission(store):
    admit(store, "a")
    store.finish("a")
    with pytest.raises(PortfolioQuotaExceeded):
        admit(store, "a")


def test_model_attempt_limit(store):
    admit(store, "a")
    for _ in range(3):
        store.reserve_attempt("a", attempt_limit=3)
    with pytest.raises(PortfolioQuotaExceeded):
        store.reserve_attempt("a", attempt_limit=3)
    assert store.execution("a")["llm_attempts"] == 3


def test_inactive_execution_cannot_call_model(store):
    with pytest.raises(PortfolioQuotaExceeded):
        store.reserve_attempt("missing", attempt_limit=3)
    admit(store, "a")
    store.finish("a")
    with pytest.raises(PortfolioQuotaExceeded):
        store.reserve_attempt("a", attempt_limit=3)


def test_finish_is_idempotent(store):
    admit(store, "a")
    store.finish("a")
    finished = store.execution("a")["finished_at"]
    store.finish("a")
    assert store.execution("a")["finished_at"] == finished


def test_allowance_survives_reopening(tmp_path):
    path = str(tmp_path / "persistent.sqlite")
    db = open_database(path)
    db.executescript(SQLITE_DDL)
    first = PortfolioQuotaStore(db)
    admit(first, "a")
    first.reserve_attempt("a", attempt_limit=1)

    second = PortfolioQuotaStore(open_database(path))
    assert second.execution("a")["llm_attempts"] == 1
    with pytest.raises(PortfolioQuotaExceeded):
        second.reserve_attempt("a", attempt_limit=1)
    with pytest.raises(PortfolioQuotaExceeded):
        admit(second, "b")


def test_parallel_admission(tmp_path):
    path = str(tmp_path / "parallel.sqlite")
    db = open_database(path)
    db.executescript(SQLITE_DDL)

    def attempt(i):
        local = PortfolioQuotaStore(open_database(path))
        try:
            local.admit(str(i), daily_limit=20, concurrent_limit=1)
            return True
        except PortfolioQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))

    assert sum(results) == 1


def test_parallel_model_reservations(tmp_path):
    path = str(tmp_path / "attempts.sqlite")
    db = open_database(path)
    db.executescript(SQLITE_DDL)
    initial = PortfolioQuotaStore(db)
    admit(initial, "a")

    def attempt(i):
        local = PortfolioQuotaStore(open_database(path))
        try:
            local.reserve_attempt("a", attempt_limit=3)
            return True
        except PortfolioQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))

    assert sum(results) == 3
    assert initial.execution("a")["llm_attempts"] == 3


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, None])
def test_invalid_limits(store, limit):
    with pytest.raises(ValueError):
        store.admit("a", daily_limit=limit, concurrent_limit=1)
    with pytest.raises(ValueError):
        store.admit("a", daily_limit=2, concurrent_limit=limit)
    with pytest.raises(ValueError):
        store.reserve_attempt("a", attempt_limit=limit)
    assert store.execution("a") is None


@pytest.mark.parametrize("path", ["complete", "structured", "step"])
def test_provider_blocked_after_quota(store, path):
    from unittest.mock import Mock
    from creditguard.llm import LLMClient, PROMPTS

    admit(store, "a")
    provider = Mock()
    provider.supports_tools = path != "complete"
    provider.complete.side_effect = RuntimeError("provider failure")
    provider.structured.side_effect = RuntimeError("provider failure")
    provider.step.side_effect = RuntimeError("provider failure")

    client = LLMClient(
        provider,
        Mock(),
        request_guard=lambda: store.reserve_attempt("a", attempt_limit=1),
        max_output_tokens=256,
    )

    def invoke():
        if path == "step":
            return client.step("agent", "system", [], [], max_tokens=1024)
        return client.call("agent", next(iter(PROMPTS)), {})

    with pytest.raises(RuntimeError, match="provider failure"):
        invoke()

    assert store.execution("a")["llm_attempts"] == 1

    with pytest.raises(PortfolioQuotaExceeded):
        invoke()

    method = getattr(provider, path)
    assert method.call_count == 1

    if path == "step":
        assert method.call_args.kwargs["max_tokens"] == 256


def test_recreated_client_retains_allowance(store):
    from unittest.mock import Mock
    from creditguard.llm import LLMClient

    admit(store, "a")
    provider = Mock()
    provider.step.side_effect = RuntimeError("provider failure")

    def client():
        return LLMClient(
            provider,
            Mock(),
            request_guard=lambda: store.reserve_attempt("a", attempt_limit=1),
        )

    with pytest.raises(RuntimeError, match="provider failure"):
        client().step("agent", "system", [], [])

    with pytest.raises(PortfolioQuotaExceeded):
        client().step("agent", "system", [], [])

    assert provider.step.call_count == 1


def test_finished_execution_blocks_provider(store):
    from unittest.mock import Mock
    from creditguard.llm import LLMClient

    admit(store, "a")
    store.finish("a")

    provider = Mock()
    client = LLMClient(
        provider,
        Mock(),
        request_guard=lambda: store.reserve_attempt("a", attempt_limit=12),
    )

    with pytest.raises(PortfolioQuotaExceeded):
        client.step("agent", "system", [], [])

    provider.step.assert_not_called()


def test_utc_day_rollover(store, monkeypatch):
    from creditguard.persistence import portfolio_quotas

    monkeypatch.setattr(portfolio_quotas.time, "time", lambda: 86400.0)
    store.admit("a", daily_limit=1, concurrent_limit=1)
    store.finish("a")

    with pytest.raises(PortfolioQuotaExceeded):
        store.admit("b", daily_limit=1, concurrent_limit=1)

    monkeypatch.setattr(portfolio_quotas.time, "time", lambda: 172800.0)
    store.admit("b", daily_limit=1, concurrent_limit=1)

    assert store.execution("a")["utc_day"] != store.execution("b")["utc_day"]
