"""A LangChain chat model test double that plays tests/scripted_model.ScriptedModel.

It is a genuine ``BaseChatModel``: LangChain's own ``bind_tools`` / ``with_structured_output`` machinery, message
types and tool-call parsing run unchanged; only the model's answers are scripted. It marks itself
``is_test_double`` so CreditGuard reports the run as *scripted*, never as live model execution.
"""
from __future__ import annotations

import json
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

from creditguard.lc_models import SCHEMAS
from creditguard.llm import ToolCall

STRUCTURED = {s.__name__ for s in SCHEMAS.values()}


def from_messages(messages):
    """LangChain messages -> CreditGuard's neutral turns (the inverse of lc_models.to_messages)."""
    system, turns = "", []
    for m in messages:
        if isinstance(m, SystemMessage):
            system = m.content
        elif isinstance(m, HumanMessage):
            turns.append({"role": "user", "text": m.content})
        elif isinstance(m, AIMessage):
            turns.append({"role": "assistant", "text": m.content if isinstance(m.content, str) else "",
                          "tool_calls": [ToolCall(c["id"], c["name"], c["args"]) for c in m.tool_calls]})
        elif isinstance(m, ToolMessage):
            res = {"id": m.tool_call_id, "content": m.content, "is_error": getattr(m, "status", "") == "error"}
            if turns and turns[-1]["role"] == "tool":
                turns[-1]["results"].append(res)
            else:
                turns.append({"role": "tool", "results": [res]})
    return system, turns


class ScriptedChatModel(BaseChatModel):
    script: Any = None
    bound_tools: list = []
    is_test_double: bool = True
    invocations: int = 0

    @property
    def _llm_type(self) -> str:
        return "creditguard-scripted"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.model_copy(update={"bound_tools": [convert_to_openai_tool(t) for t in tools]})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        system, turns = from_messages(messages)
        tools = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                  "schema": t["function"].get("parameters", {})} for t in self.bound_tools]
        if len(tools) == 1 and tools[0]["name"] in STRUCTURED:
            # with_structured_output binds the schema as a tool; answer by calling it with the scripted JSON
            res = self.script.step(system, turns, [])
            calls = [{"name": tools[0]["name"], "args": json.loads(res.text), "id": "call_structured",
                      "type": "tool_call"}]
            text = ""
        else:
            res = self.script.step(system, turns, tools)
            calls = [{"name": c.name, "args": c.args, "id": c.id, "type": "tool_call"} for c in res.tool_calls]
            text = res.text
        msg = AIMessage(content=text, tool_calls=calls, usage_metadata={
            "input_tokens": res.prompt_tokens, "output_tokens": res.completion_tokens,
            "total_tokens": res.prompt_tokens + res.completion_tokens})
        return ChatResult(generations=[ChatGeneration(message=msg)])
