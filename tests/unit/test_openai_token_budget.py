import json

import httpx
import pytest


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



@pytest.mark.parametrize("budget", [256, 1024, 2048])
@pytest.mark.parametrize("with_tools", [False, True])
def test_responses_request_token_budget(budget, with_tools, require_dependency):
    ChatOpenAI = require_dependency("langchain_openai").ChatOpenAI
    from creditguard.lc_models import LangChainProvider

    captured = []

    def intercept(request):
        captured.append({
            "path": request.url.path,
            "body": json.loads(request.content),
        })
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Intentional offline request interception",
                    "type": "invalid_request_error",
                }
            },
        )

    transport = httpx.MockTransport(intercept)

    with httpx.Client(transport=transport) as client:
        model = ChatOpenAI(
            model="gpt-6.2-sol",
            api_key="unit-test-placeholder",
            use_responses_api=True,
            store=False,
            max_tokens=4096,
            max_retries=0,
            http_client=client,
        )

        provider = LangChainProvider(
            "openai",
            "gpt-6.2-sol",
            0.0,
            chat_model=model,
        )

        tools = []

        if with_tools:
            tools = [{
                "name": "retrieve_financial_data",
                "description": "Retrieve synthetic financial data",
                "schema": {
                    "type": "object",
                    "properties": {
                        "period": {"type": "string"}
                    },
                    "required": ["period"],
                    "additionalProperties": False,
                },
            }]

        from creditguard.llm import LLMError

        with pytest.raises(LLMError):
            provider.step(
                "Synthetic regression test.",
                [{"role": "user", "text": "Test request"}],
                tools,
                max_tokens=budget,
            )

    assert len(captured) == 1

    request = captured[0]
    body = request["body"]

    assert request["path"].endswith("/responses")
    assert body["model"] == "gpt-6.2-sol"
    assert body["max_output_tokens"] == budget
    assert body["store"] is False
    assert "temperature" not in body
    assert "seed" not in body

    if with_tools:
        assert body["tools"][0]["name"] == "retrieve_financial_data"
    else:
        assert not body.get("tools")


@pytest.mark.parametrize("budget", [0, -1, True, 1.5, "1024", None])
def test_invalid_token_budget_is_rejected(budget, require_dependency):
    require_dependency("langchain_core")
    from creditguard.lc_models import LangChainProvider

    provider = LangChainProvider(
        "openai",
        "gpt-6.2-sol",
        0.0,
        chat_model=object(),
    )

    with pytest.raises(ValueError, match="positive integer"):
        provider.step(
            "Synthetic regression test.",
            [],
            [],
            max_tokens=budget,
        )

def test_concurrent_requests_preserve_token_budgets(require_dependency):
    ChatOpenAI = require_dependency("langchain_openai").ChatOpenAI
    from creditguard.lc_models import LangChainProvider

    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock
    from creditguard.llm import LLMError

    captured = []
    lock = Lock()
    budgets = [256, 512, 1024, 2048]
    barrier = Barrier(len(budgets))

    def intercept(request):
        body = json.loads(request.content)

        with lock:
            captured.append(body)

        barrier.wait(timeout=30)

        return httpx.Response(
            400,
            json={"error": {
                "message": "Intentional offline interception",
                "type": "invalid_request_error",
            }},
        )

    with httpx.Client(
        transport=httpx.MockTransport(intercept)
    ) as client:
        model = ChatOpenAI(
            model="gpt-6.2-sol",
            api_key="unit-test-placeholder",
            use_responses_api=True,
            store=False,
            max_tokens=4096,
            max_retries=0,
            http_client=client,
        )

        provider = LangChainProvider(
            "openai", "gpt-6.2-sol", 0.0,
            chat_model=model,
        )

        def invoke(budget):
            with pytest.raises(LLMError):
                provider.step(
                    "Synthetic regression test.",
                    [{"role": "user", "text": str(budget)}],
                    [],
                    max_tokens=budget,
                )

        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(invoke, budgets))

        assert provider.chat.max_tokens == 4096

    assert len(captured) == 4
    assert sorted(
        body["max_output_tokens"] for body in captured
    ) == budgets

    for body in captured:
        assert str(body["max_output_tokens"]) in [
            item.get("content")
            for item in body["input"]
            if item.get("role") == "user"
        ] or any(
            part.get("text") == str(body["max_output_tokens"])
            for item in body["input"]
            if item.get("role") == "user"
            and isinstance(item.get("content"), list)
            for part in item["content"]
            if isinstance(part, dict)
        )


@pytest.mark.parametrize("budget", [256, 1024])
def test_anthropic_request_token_budget(budget, require_dependency):
    ChatAnthropic = require_dependency("langchain_anthropic").ChatAnthropic
    httpx2 = require_dependency("httpx2")
    from creditguard.lc_models import LangChainProvider
    from creditguard.llm import LLMError

    captured = []

    def intercept(request):
        captured.append(json.loads(request.content))
        return httpx2.Response(
            400,
            json={
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": "Intentional offline interception",
                },
            },
        )

    with httpx2.Client(
        transport=httpx2.MockTransport(intercept)
    ) as client:
        model = ChatAnthropic(
            model="claude-sonnet-5-5",
            api_key="unit-test-placeholder",
            base_url="http://127.0.0.1:1",
            max_tokens=4096,
            max_retries=0,
            http_client=client,
        )

        provider = LangChainProvider(
            "anthropic", "claude-sonnet-5-5", 0.0,
            chat_model=model,
        )

        with pytest.raises(LLMError):
            provider.step(
                "Synthetic regression test.",
                [{"role": "user", "text": "Test request"}],
                [],
                max_tokens=budget,
            )

        assert provider.chat.max_tokens == 4096

    assert len(captured) == 1
    assert captured[0]["max_tokens"] == budget


@pytest.mark.parametrize("budget", [256, 1024, 4096])
def test_structured_request_token_budget(budget, require_dependency):
    ChatOpenAI = require_dependency("langchain_openai").ChatOpenAI
    from pydantic import BaseModel
    from creditguard.lc_models import LangChainProvider
    from creditguard.llm import LLMError

    class SyntheticResult(BaseModel):
        revenue: int

    captured = []

    def intercept(request):
        captured.append({
            "path": request.url.path,
            "body": json.loads(request.content),
        })
        return httpx.Response(
            400,
            json={"error": {
                "message": "Intentional offline interception",
                "type": "invalid_request_error",
            }},
        )

    with httpx.Client(
        transport=httpx.MockTransport(intercept)
    ) as client:
        model = ChatOpenAI(
            model="gpt-6.2-sol",
            api_key="unit-test-placeholder",
            use_responses_api=True,
            store=False,
            max_tokens=4096,
            max_retries=0,
            http_client=client,
        )

        provider = LangChainProvider(
            "openai", "gpt-6.2-sol", 0.0,
            chat_model=model,
        )

        provider.chat = provider.chat.model_copy(
            update={"max_tokens": budget}
        )

        structured = provider.chat.with_structured_output(
            SyntheticResult,
            method="json_schema",
            include_raw=True,
        )

        with pytest.raises(Exception):
            structured.invoke("Return synthetic revenue of 26000000.")

    assert len(captured) == 1
    request = captured[0]
    assert request["path"].endswith("/responses")
    assert request["body"]["max_output_tokens"] == budget
    assert request["body"]["store"] is False
    assert model.max_tokens == 4096
