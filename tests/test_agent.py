import os
import tempfile

os.environ.setdefault("PROCUREFLOW_DB", os.path.join(tempfile.mkdtemp(), "agent.db"))

import pytest  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from app.agent import build_graph  # noqa: E402
from app.llm import FailoverLLM  # noqa: E402
from app.seed import seed  # noqa: E402
from app.tools import READ_ONLY_TOOLS  # noqa: E402

seed()


class ScriptedLLM:
    """Stands in for a real model: first asks for a tool, then answers from its result."""

    def __init__(self):
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content="", tool_calls=[
                {"name": "get_low_stock_items", "args": {}, "id": "call_1"}])
        tool_output = messages[-1].content
        return AIMessage(content=f"Low stock data received: {tool_output[:60]}")


def test_agent_calls_tool_then_answers():
    result = build_graph(ScriptedLLM()).invoke({"messages": [("user", "What is low on stock?")]})
    kinds = [m.type for m in result["messages"]]
    assert kinds == ["human", "ai", "tool", "ai"]
    assert "SKU-" in result["messages"][2].content  # real seeded data came back from the tool


class Boom:
    def invoke(self, messages):
        raise RuntimeError("429 rate limit")


class Ok:
    def invoke(self, messages):
        return AIMessage(content="fallback answered")


def test_failover_moves_to_next_provider():
    llm = FailoverLLM(clients=[("gemini", Boom()), ("groq", Ok())])
    assert llm.invoke([]).content == "fallback answered"
    assert llm.last_provider == "groq"


def test_failover_raises_when_all_fail():
    llm = FailoverLLM(clients=[("gemini", Boom()), ("groq", Boom())])
    with pytest.raises(RuntimeError, match="All LLM providers failed"):
        llm.invoke([])


def test_only_read_only_tools_are_exposed():
    names = {t.name for t in READ_ONLY_TOOLS}
    assert names == {"get_low_stock_items", "get_item", "search_inventory", "list_suppliers", "list_customers", "list_deals"}
    assert not any(w in n for n in names for w in ("create", "update", "delete", "send"))


def test_provider_clients_use_the_right_integration(monkeypatch):
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_openai import ChatOpenAI

    from app.llm import build_client

    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    assert isinstance(build_client("gemini"), ChatGoogleGenerativeAI)
    assert isinstance(build_client("groq"), ChatOpenAI)
