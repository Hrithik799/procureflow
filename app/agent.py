"""LangGraph agent: read-only ERP/CRM assistant (step 2)."""
import sys

from langchain_core.messages import SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.llm import FailoverLLM
from app.tools import READ_ONLY_TOOLS

SYSTEM_PROMPT = (
    "You are ProcureFlow, an assistant for procurement and sales staff. "
    "Answer ONLY from data returned by your tools; never invent stock levels, prices, "
    "suppliers or deals. If the data is not available, say so. "
    "Flag any supplier that is not approved. "
    "Money values have no currency in the data: show plain numbers and never assume a currency. "
    "You can only read data right now: you cannot create orders or change records."
)


def build_graph(llm, tools=READ_ONLY_TOOLS):
    def agent(state: MessagesState):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
        return {"messages": [llm.invoke(messages)]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)  # tool call -> tools, else END
    graph.add_edge("tools", "agent")
    return graph.compile()


def text_of(content) -> str:
    """Gemini returns content blocks (text + signature); keep only the text."""
    if isinstance(content, str):
        return content
    return "".join(
        b.get("text", "") for b in content
        if isinstance(b, dict) and b.get("type") == "text"
    )


def ask(question: str, llm=None) -> tuple[str, str | None]:
    llm = llm or FailoverLLM(tools=READ_ONLY_TOOLS)
    app = build_graph(llm)
    result = app.invoke({"messages": [("user", question)]}, {"recursion_limit": 8})
    provider = getattr(llm, "last_provider", None)
    return text_of(result["messages"][-1].content), provider


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Which items are low on stock, and are their suppliers approved?"
    answer, provider = ask(q)
    print(f"[answered by: {provider}]\n{answer}")