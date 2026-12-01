"""Offline security regression for restricted portfolio deployments."""
from copy import deepcopy
from dataclasses import replace

import pytest

from creditguard.config import ConfigError, Settings
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK
from creditguard.security.portfolio import enforce_portfolio_inputs


@pytest.fixture
def portfolio():
    return Settings(
        portfolio_mode=True,
        app_env="staging",
        auth_mode="demo",
        validator_mode="not_performed",
        uaas_test_endpoint=False,
        orchestrator="langgraph",
    )


def test_portfolio_mode_disabled_by_default():
    assert Settings().portfolio_mode is False


@pytest.mark.parametrize("field,value", [
    ("app_env", "development"),
    ("auth_mode", "legacy"),
    ("validator_mode", "mock"),
    ("uaas_test_endpoint", True),
    ("orchestrator", "legacy"),
])
def test_unsafe_portfolio_configuration_rejected(portfolio, field, value):
    with pytest.raises(ConfigError, match="PORTFOLIO_MODE"):
        replace(portfolio, **{field: value}).validate()


def test_portfolio_fault_injection_disabled(portfolio):
    assert portfolio.fault_injection_allowed is False


def test_local_fault_injection_preserved():
    assert Settings(app_env="development").fault_injection_allowed is True


def test_production_fault_injection_disabled():
    assert Settings(app_env="production").fault_injection_allowed is False


def test_canonical_atlas_inputs_allowed(portfolio):
    enforce_portfolio_inputs(portfolio, ATLAS_TASK, deepcopy(ATLAS_DOCS))


@pytest.mark.parametrize("change", [
    "task", "text", "id", "missing", "extra",
    "reordered", "duplicate", "seed", "malformed",
])
def test_noncanonical_inputs_rejected(portfolio, change):
    task = ATLAS_TASK
    docs = deepcopy(ATLAS_DOCS)
    seed = None

    if change == "task":
        task += " Additional instructions."
    elif change == "text":
        docs[0]["text"] += " Modified content."
    elif change == "id":
        docs[0]["id"] = "different-document"
    elif change == "missing":
        docs.pop()
    elif change == "extra":
        docs.append({"id": "extra", "text": "DEMO DATA"})
    elif change == "reordered":
        docs.reverse()
    elif change == "duplicate":
        docs[1] = docs[0]
    elif change == "seed":
        seed = 42
    elif change == "malformed":
        docs = [{}]

    with pytest.raises(PermissionError):
        enforce_portfolio_inputs(portfolio, task, docs, seed=seed)


def test_normal_development_inputs_unrestricted():
    enforce_portfolio_inputs(
        Settings(),
        "Custom development task",
        [{"id": "test", "text": "Test document"}],
        seed=42,
    )
