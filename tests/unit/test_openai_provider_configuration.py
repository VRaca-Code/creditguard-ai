import pytest

from creditguard.config import ConfigError, Settings
from creditguard.llm import build_provider

@pytest.fixture
def require_dependency():
    import importlib
    import os

    def require(module):
        try:
            return importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
                pytest.fail(f"Required dependency unavailable: {module}: {exc}")
            pytest.skip(f"Optional dependency unavailable: {module}: {exc}")

    return require



def test_default_llm_configuration(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT_S", raising=False)
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)

    settings = Settings.from_env()

    assert settings.llm_timeout_s == 120.0
    assert settings.llm_reasoning_effort is None


def test_explicit_llm_configuration(monkeypatch):
    monkeypatch.setenv("LLM_TIMEOUT_S", "90")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "medium")

    settings = Settings.from_env()

    assert settings.llm_timeout_s == 90.0
    assert settings.llm_reasoning_effort == "medium"


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_invalid_timeout_is_rejected(timeout):
    settings = Settings(
        uaas_test_endpoint=False,
        llm_timeout_s=timeout,
    )

    with pytest.raises(ConfigError, match="LLM_TIMEOUT_S"):
        settings.validate()


def test_invalid_reasoning_effort_is_rejected():
    settings = Settings(
        uaas_test_endpoint=False,
        llm_reasoning_effort="invalid",
    )

    with pytest.raises(ConfigError, match="LLM_REASONING_EFFORT"):
        settings.validate()


def test_reasoning_requires_supported_provider():
    settings = Settings(
        uaas_test_endpoint=False,
        llm_reasoning_effort="medium",
    )

    with pytest.raises(ConfigError, match="LLM_REASONING_EFFORT"):
        settings.validate()


def test_openai_responses_configuration(monkeypatch, require_dependency):
    require_dependency("langchain_openai")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")

    provider = build_provider(
        "langchain_openai",
        "gpt-6.2-sol",
        0.0,
        timeout=120,
        reasoning_effort="medium",
    )

    assert provider.chat.use_responses_api is True
    assert provider.chat.store is False
    assert provider.chat.max_retries == 0
    assert provider.chat.reasoning == {"effort": "medium"}
    assert provider.chat.request_timeout == 120
    assert provider.chat.temperature is None


def test_openai_reasoning_default(monkeypatch, require_dependency):
    require_dependency("langchain_openai")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")

    provider = build_provider(
        "langchain_openai",
        "gpt-6.2-sol",
        0.0,
    )

    assert provider.chat.reasoning is None
    assert provider.chat.use_responses_api is True


def test_responses_model_does_not_forward_seed(monkeypatch, require_dependency):
    require_dependency("langchain_openai")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")

    provider = build_provider(
        "langchain_openai",
        "gpt-6.2-sol",
        0.0,
    )

    model = provider._model(12345)

    assert getattr(model, "seed", None) is None


def test_anthropic_configuration_is_preserved(monkeypatch, require_dependency):
    require_dependency("langchain_anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unit-test-placeholder")

    provider = build_provider(
        "langchain_anthropic",
        "claude-sonnet-5-5",
        0.0,
        timeout=90,
    )

    assert provider.name == "langchain_anthropic"
    assert provider.chat.temperature == 0.0
    assert provider.chat.max_retries == 1


def test_deterministic_provider_is_preserved():
    provider = build_provider(
        "deterministic",
        "deterministic-offline-v1",
        0.0,
    )

    assert provider.name == "deterministic"
    assert provider.supports_tools is False
