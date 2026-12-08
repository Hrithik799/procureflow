"""LangGraph agent: ERP/CRM assistant that reads data, drafts POs, and submits them only after human approval."""
import os
import sys
import uuid

from langchain_core.messages import SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import Command

from app import audit

from app.llm import FailoverLLM
from app.tools import AGENT_TOOLS

SYSTEM_PROMPT = (
    "You are ProcureFlow, an assistant for procurement and sales staff. "
    "Answer ONLY from data returned by your tools; never invent stock levels, prices, "
    "suppliers or deals. If the data is not available, say so. "
    "Flag any supplier that is not approved. "
    "Money values have no currency in the data: show plain numbers and never assume a currency. "
    "You can read data and create DRAFT purchase orders with draft_purchase_order. "
    "A draft is not an order. To submit one, call submit_purchase_order: the system then asks a human "
    "reviewer to approve, and you cannot approve or bypass that. If the reviewer declines, tell the user "
    "it was NOT submitted. Never claim a PO was submitted unless the tool result says status 'submitted'. "
    "If the user names an item instead of a SKU, find it with search_inventory; if several items match, "
    "ask which one they mean instead of guessing. "
    "Use exactly the supplier, item (SKU) and quantity the user asked for. If a request cannot be drafted as "
    "asked (for example the supplier does not sell that item, or a rule rejects it), explain why and stop. "
    "Never substitute a different supplier, item or quantity to make a draft pass validation; you may suggest "
    "an alternative in words, but never draft it unless the user asks. "
    "Use suggest_reorder_quantities only when the user did not give a quantity, and do not do arithmetic yourself."
)


def build_graph(llm, tools=AGENT_TOOLS, checkpointer=None):
    def agent(state: MessagesState):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
        return {"messages": [llm.invoke(messages)]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)  # tool call -> tools, else END
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=checkpointer)


def text_of(content) -> str:
    """Gemini returns content blocks (text + signature); keep only the text."""
    if isinstance(content, str):
        return content
    return "".join(
        b.get("text", "") for b in content
        if isinstance(b, dict) and b.get("type") == "text"
    )


def cli_approve(request: dict) -> dict:
    """Ask the human reviewer in the terminal. Returns the decision the graph resumes with."""
    print("\n=== APPROVAL REQUIRED ===")
    print(f"Original request: {request.get('user_request', '(not recorded)')}")
    print(f"PO #{request['po_id']}  supplier: {request['supplier']}  total: {request['total']}")
    for line in request["lines"]:
        print(f"  - {line['sku']}  {line['name']}  qty {line['qty']} @ {line['unit_cost']}")
    approved = input("Approve and submit this purchase order? [y/N]: ").strip().lower() == "y"
    reviewer = os.getenv("REVIEWER_NAME") or input("Your name (for the audit log): ").strip()
    return {"approved": approved, "reviewer": reviewer}


def run_agent(question: str, llm, approve_fn=cli_approve, metadata: dict | None = None,
              tags: list[str] | None = None) -> dict:
    """Run one question through the graph, handling human-approval pauses.
    Returns the messages, the final answer and every approval request that was raised."""
    app = build_graph(llm, checkpointer=MemorySaver())
    config = {"recursion_limit": 12, "configurable": {"thread_id": str(uuid.uuid4())},
              "metadata": metadata or {}, "tags": tags or []}
    approvals: list[dict] = []
    try:
        result = app.invoke({"messages": [("user", question)]}, config)
        for _ in range(5):  # the graph pauses here whenever a human decision is needed
            pending = result.get("__interrupt__")
            if not pending:
                break
            request = pending[0].value
            approvals.append(request)
            audit.log("agent", "po_submit_requested",
                      {"po_id": request["po_id"], "total": request["total"], "user_request": question[:300]})
            result = app.invoke(Command(resume=approve_fn({**request, "user_request": question})), config)
    except Exception as exc:  # keep what happened so far, so a loop or crash can be diagnosed
        exc.partial_messages = app.get_state(config).values.get("messages", [])
        raise
    return {"messages": result["messages"], "answer": text_of(result["messages"][-1].content),
            "approvals": approvals}


def ask(question: str, llm=None, approve_fn=cli_approve) -> tuple[str, str | None]:
    llm = llm or FailoverLLM(tools=AGENT_TOOLS)
    run = run_agent(question, llm, approve_fn)
    used = getattr(llm, "providers_used", None)
    provider = ", ".join(dict.fromkeys(used)) if used else getattr(llm, "last_provider", None)
    return run["answer"], provider


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Which items are low on stock, and are their suppliers approved?"
    answer, provider = ask(q)
    print(f"[providers used: {provider}]\n{answer}")
