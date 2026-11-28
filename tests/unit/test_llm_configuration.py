"""LLM configuration for v0.9.0: OpenAI is the primary live provider, Anthropic the alternative, the
deterministic provider stays the code default for regression tests, and a live provider without its key
refuses to start (no silent fallback). No live model call is made here; these tests check configuration,
request construction and error redaction only."""
import logging

import pytest

from conftest import AUTH, call, invoke_body, settings
from creditguard import interface_a, llm
from creditguard.app import create_app
from creditguard.config import (DEFAULT_ANTHROPIC_MODEL, DEFAULT_OPENAI_MODEL, DETERMINISTIC_MODEL,
                                PRIMARY_LIVE_PROVIDER, ConfigError, Settings, _default_model)
from creditguard.demo_data import SCENARIOS
from creditguard.llm import LLMError, build_provider, openai_fixed_temperature

LLM_ENV = ("LLM_PROVIDER", "LLM_MODEL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "VALIDATOR_MODE",
           "UAAS_TEST_ENDPOINT", "CREDITGUARD_UAAS_TOKEN", "APP_ENV")


@pytest.fixture
def clean_env(monkeypatch):
    for k in LLM_ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("UAAS_TEST_ENDPOINT", "false")
    return monkeypatch


def test_openai_is_the_primary_provider_with_a_configurable_model():
    assert PRIMARY_LIVE_PROVIDER == "langchain_openai"
    assert DEFAULT_OPENAI_MODEL == "gpt-6.2-sol"
    assert _default_model("langchain_openai") == "gpt-6.2-sol"
    assert _default_model("openai_compatible") == "gpt-6.2-sol"
    assert _default_model("langchain_anthropic") == DEFAULT_ANTHROPIC_MODEL == "claude-sonnet-5-5"
    assert _default_model("anthropic") == DEFAULT_ANTHROPIC_MODEL
    assert _default_model("deterministic") == DETERMINISTIC_MODEL


def test_code_default_stays_deterministic_for_regression(clean_env):
    s = Settings.from_env()
    assert s.llm_provider == "deterministic" and s.llm_model == DETERMINISTIC_MODEL
    s.validate()  # needs no key


@pytest.mark.parametrize("provider,key", [("langchain_openai", "OPENAI_API_KEY"),
                                          ("openai_compatible", "OPENAI_API_KEY"),
                                          ("langchain_anthropic", "ANTHROPIC_API_KEY"),
                                          ("anthropic", "ANTHROPIC_API_KEY")])
def test_live_provider_without_its_key_refuses_to_start(clean_env, provider, key):
    clean_env.setenv("LLM_PROVIDER", provider)
    s = Settings.from_env()
    with pytest.raises(ConfigError) as err:
        s.validate()
    assert key in str(err.value) and "never falls back" in str(err.value)


def test_model_id_comes_from_the_environment(clean_env):
    clean_env.setenv("LLM_PROVIDER", "langchain_openai")
    clean_env.setenv("OPENAI_API_KEY", "placeholder-not-a-key")
    assert Settings.from_env().llm_model == "gpt-6.2-sol"
    clean_env.setenv("LLM_MODEL", "gpt-6.2-astra")
    s = Settings.from_env()
    s.validate()
    assert s.llm_model == "gpt-6.2-astra"


@pytest.mark.parametrize("model,fixed", [("gpt-6.2-sol", True), ("gpt-6.2-astra", True), ("gpt-5", True),
                                         ("o3-mini", True), ("gpt-4o", False), ("GPT-6.2-SOL", True)])
def test_openai_reasoning_models_omit_temperature(model, fixed):
    assert openai_fixed_temperature("openai", model) is fixed
    assert openai_fixed_temperature("anthropic", model) is False


def test_openai_request_for_gpt_6_2_sol_has_no_temperature(monkeypatch):
    sent = {}

    def fake_post(url, headers, body, timeout):
        sent.update(url=url, body=body)
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1}}

    monkeypatch.setattr(llm, "_post", fake_post)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    provider = build_provider("openai_compatible", "gpt-6.2-sol", 0.0)
    assert provider.model == "gpt-6.2-sol"
    out = provider.step("system", [{"role": "user", "text": "hello"}], [], max_tokens=64)
    assert out.text == "ok"
    assert sent["url"] == "https://api.openai.com/v1/chat/completions"
    assert "temperature" not in sent["body"] and sent["body"]["max_completion_tokens"] == 64
    assert "max_tokens" not in sent["body"]

    provider = build_provider("openai_compatible", "gpt-4o", 0.0)
    provider.step("system", [{"role": "user", "text": "hello"}], [], max_tokens=64)
    assert sent["body"]["temperature"] == 0.0 and sent["body"]["max_tokens"] == 64


def test_llm_error_messages_are_redacted():
    err = LLMError("the model provider rejected the request (401): Incorrect API key sk-proj-abcdefgh12345678", 500)
    assert "sk-proj-abcdefgh12345678" not in str(err) and "[REDACTED]" in str(err)
    assert err.status == 500


def test_interface_a_does_not_log_or_return_provider_secrets(tmp_path, monkeypatch, caplog):
    def failing_run_case(*a, **kw):
        raise LLMError("upstream said: Bearer abcdefghijklmnop1234 is invalid", 500)

    monkeypatch.setattr(interface_a, "run_case", failing_run_case)
    app = create_app(settings(tmp_path))
    sc = SCENARIOS[0]
    with caplog.at_level(logging.WARNING):
        r = call(app, "POST", "/uaas/invoke", invoke_body(sc["task"], sc["documents"]), AUTH)
    assert r.status_code == 500
    assert "abcdefghijklmnop1234" not in r.body.decode()
    assert "[REDACTED]" in r.body.decode()
    assert "abcdefghijklmnop1234" not in caplog.text and "model call failed" in caplog.text
