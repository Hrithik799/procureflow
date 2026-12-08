"""LangGraph agent: ERP/CRM assistant that can read data and draft purchase orders."""
import sys

from langchain_core.messages import SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.llm import FailoverLLM
from app.tools import AGENT_TOOLS

SYSTEM_PROMPT = (
    "You are ProcureFlow, an assistant for procurement and sales staff. "
    "Answer ONLY from data returned by your tools; never invent stock levels, prices, "
    "suppliers or deals. If the data is not available, say so. "
    "Flag any supplier that is not approved. "
    "Money values have no currency in the data: show plain numbers and never assume a currency. "
    "You can read data and create DRAFT purchase orders with draft_purchase_order. "
    "A draft is not an order: a human must approve it, and you cannot submit or approve anything. "
    "Use suggest_reorder_quantities for quantities; do not do arithmetic yourself. "
    "If a draft is rejected, explain the validation errors to the user. "
    "Never change the supplier or quantities on your own to get around a rule."
)


def build_graph(llm, tools=AGENT_TOOLS):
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
    llm = llm or FailoverLLM(tools=AGENT_TOOLS)
    app = build_graph(llm)
    result = app.invoke({"messages": [("user", question)]}, {"recursion_limit": 8})
    provider = getattr(llm, "last_provider", None)
    return text_of(result["messages"][-1].content), provider


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Which items are low on stock, and are their suppliers approved?"
    answer, provider = ask(q)
    print(f"[answered by: {provider}]\n{answer}")