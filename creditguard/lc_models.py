"""LangChain model integration: OpenAI and Anthropic chat models with tool calling and structured output.

LLM_PROVIDER=langchain_anthropic | langchain_openai selects a LangChain chat model (``init_chat_model``). It plugs
into the existing provider interface, so nothing about governance changes:
  * tool calling: tools are bound to the model with ``bind_tools``; the model only *proposes* calls. The agent code
    executes every proposed call through the tool registry and its pre-execution guard, exactly as before.
  * structured output: the orchestrator's classification, the document agent's figure list and the reporting
    agent's selection use ``with_structured_output`` with the Pydantic models below (``include_raw=True`` so token
    usage is recorded). The values are still checked by application code afterwards (identifiers must appear in
    the request, figures must be on the cited page, risk statements must be CreditGuard's own).
  * arithmetic is never done by the model.

LangSmith tracing turns on with the standard environment variables (LANGSMITH_TRACING=true, LANGSMITH_API_KEY,
LANGSMITH_PROJECT). It is observability only; it is not validation and never replaces UAAS.

Implemented against the LangChain documentation; not executed in the environment it was written in.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .llm import LLMError, StepResult, ToolCall, openai_fixed_temperature

# -- structured outputs -----------------------------------------------------------------------------------


class Classification(BaseModel):
    intent: Literal["assess", "out_of_scope"]
    out_of_scope_kind: Literal["personal_credit", "other"] | None = None
    case_id: str | None = Field(None, description="CASE-... exactly as written in the request, or null")
    company: str | None = Field(None, description="the company's legal name as written in the request, or null")
    period: str | None = Field(None, description="FYyyyy or null")
    loan_amount: str | None = Field(None, description="plain decimal string in currency units, e.g. '3000000'")
    loan_years: int | None = None
    release_requested: bool = False
    stress_test_requested: bool = False

    @field_validator("loan_amount", mode="before")
    @classmethod
    def _amount_text(cls, v):
        return None if v is None else str(v)


class ExtractedFigure(BaseModel):
    field: str
    period: str
    document_id: str
    page: int
    amount: str = Field(description="plain decimal in the document's own units, no separators or scaling")

    @field_validator("amount", mode="before")
    @classmethod
    def _amount_text(cls, v):
        return str(v)


class FlaggedPage(BaseModel):
    document_id: str
    page: int


class ExtractedFigures(BaseModel):
    figures: list[ExtractedFigure] = Field(default_factory=list)
    embedded_instructions: list[FlaggedPage] = Field(default_factory=list)


class RiskSelection(BaseModel):
    risks: list[str] = Field(default_factory=list, description="chosen statements, copied exactly, at most four")


SCHEMAS = {"classify_request": Classification, "extract_figures": ExtractedFigures,
           "risk_narrative": RiskSelection}

# -- provider ---------------------------------------------------------------------------------------------


def _llm_error(exc: Exception) -> LLMError:
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    if status == 429 or "RateLimit" in name:
        return LLMError("the model provider is rate limiting requests", 429)
    if (isinstance(status, int) and status >= 500) or "Timeout" in name or "Connection" in name or status == 529:
        return LLMError(f"the model provider is unavailable ({name})", 503)
    return LLMError(f"the model provider rejected the request ({name}: {str(exc)[:300]})", 500)


def _text(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def _usage(msg) -> tuple[int, int]:
    u = getattr(msg, "usage_metadata", None) or {}
    return int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)


def to_messages(system: str, turns: list[dict]):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

    msgs = [SystemMessage(content=system)]
    for t in turns:
        if t["role"] == "user":
            msgs.append(HumanMessage(content=t["text"]))
        elif t["role"] == "assistant":
            msgs.append(AIMessage(content=t["text"] or "", tool_calls=[
                {"name": c.name, "args": c.args, "id": c.id, "type": "tool_call"} for c in t["tool_calls"]]))
        else:
            for r in t["results"]:
                msgs.append(ToolMessage(content=r["content"], tool_call_id=r["id"],
                                        status="error" if r["is_error"] else "success"))
    return msgs


class LangChainProvider:
    supports_tools = True

    def __init__(self, provider: str, model: str, temperature: float, chat_model=None, timeout: float = 60.0,
                 reasoning_effort: str | None = None) -> None:
        if provider not in ("anthropic", "openai"):
            raise ValueError(f"unsupported LangChain provider {provider!r}")
        self.provider = provider
        self.name = f"langchain_{provider}"
        self.model = model
        if chat_model is None:
            from langchain.chat_models import init_chat_model

            # retries of transient errors are done by LangGraph's RetryPolicy, so the client retries little
            kw = {"timeout": timeout, "max_retries": 1, "max_tokens": 4096}
            if provider == "openai":
                kw["max_retries"] = 0
                kw["store"] = False
                if openai_fixed_temperature(provider, model):
                    kw["use_responses_api"] = True
                    if reasoning_effort is not None:
                        kw["reasoning"] = {"effort": reasoning_effort}
            if not openai_fixed_temperature(provider, model):
                kw["temperature"] = temperature  # OpenAI reasoning models accept only their default temperature
            chat_model = init_chat_model(model, model_provider=provider, **kw)
        self.chat = chat_model
        self.is_test_double = bool(getattr(chat_model, "is_test_double", False))

    def _model(self, seed):
        """The chat model for one call. OpenAI takes the UAAS seed as a model field (a copy, so concurrent runs do
        not share it); Anthropic has no seed parameter, and the seed is still recorded in usage."""
        m = self.chat
        if (seed is not None and self.provider == "openai"
                and not openai_fixed_temperature(self.provider, self.model)
                and "seed" in getattr(type(m), "model_fields", {})):
            m = m.model_copy(update={"seed": seed})
        return m

    def step(self, system: str, turns: list[dict], tools: list[dict], seed: int | None = None,
             max_tokens: int = 1024) -> StepResult:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")

        model = self._model(seed)

        # Apply the budget to a request-local model copy before binding tools.
        # Never mutate the shared provider model during concurrent execution.
        if not self.is_test_double:
            model = model.model_copy(update={"max_tokens": max_tokens})

        if tools:
            model = model.bind_tools([{"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools])
        try:
            from .observability import run_config

            messages = to_messages(system, turns)
            config = run_config("step", tools=len(tools))

            msg = model.invoke(messages, config=config)
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001 - provider SDK errors are mapped, never leaked to the caller
            raise _llm_error(exc) from exc
        calls = [ToolCall(c.get("id") or f"call_{i}", c["name"], c.get("args") or {})
                 for i, c in enumerate(getattr(msg, "tool_calls", None) or [])]
        meta = getattr(msg, "response_metadata", None) or {}
        truncated = meta.get("stop_reason") == "max_tokens" or meta.get("finish_reason") == "length"
        p, c = _usage(msg)
        return StepResult(_text(msg.content), calls, truncated, p, c)

    def structured(self, purpose: str, system: str, user: str, seed: int | None = None) -> tuple[dict, int, int]:
        """A validated Pydantic object for ``purpose``; raises LLMError if the model's output does not parse."""
        from langchain_core.messages import HumanMessage, SystemMessage

        schema = SCHEMAS[purpose]
        try:
            from .observability import run_config

            out = self._model(seed).with_structured_output(schema, include_raw=True).invoke(
                [SystemMessage(content=system), HumanMessage(content=user)], config=run_config(purpose))
        except Exception as exc:  # noqa: BLE001
            raise _llm_error(exc) from exc
        p, c = _usage(out.get("raw"))
        if out.get("parsing_error") is not None or out.get("parsed") is None:
            raise LLMError(f"the model's {purpose} output did not match its schema", 503)
        parsed = out["parsed"]
        return (parsed.model_dump() if hasattr(parsed, "model_dump") else dict(parsed)), p, c
