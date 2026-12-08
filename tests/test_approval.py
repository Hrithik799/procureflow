import os
import tempfile

os.environ.setdefault("PROCUREFLOW_DB", os.path.join(tempfile.mkdtemp(), "approval.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from app import audit  # noqa: E402
from app.agent import ask, build_graph  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.main import app as api  # noqa: E402
from app.po import draft_po, get_po, submit_po  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    seed()


def status(po_id):
    return get_po(po_id)["status"]


def actions():
    return [r["action"] for r in reversed(audit.recent(100))]


class SubmitLLM:
    """Scripted model: asks to submit PO 1, then reports what the tool said."""

    def __init__(self, po_id=1):
        self.po_id, self.calls = po_id, 0

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content="", tool_calls=[
                {"name": "submit_purchase_order", "args": {"po_id": self.po_id}, "id": "s1"}])
        return AIMessage(content="tool said: " + messages[-1].content)


def test_submit_requires_a_named_approver():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    for bad in ("", "   ", None):
        with pytest.raises(ValueError):
            submit_po(1, bad)
    assert status(1) == "draft"


def test_submission_is_exactly_once():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    first = submit_po(1, "asha")
    second = submit_po(1, "asha")
    assert first["status"] == "submitted"
    assert second["status"] == "already_submitted"
    assert actions().count("po_submitted") == 1


def test_rules_are_rechecked_at_submit_time():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    with get_conn() as conn:  # supplier loses approval after the draft was made
        conn.execute("UPDATE suppliers SET approved = 0 WHERE id = 2")
    result = submit_po(1, "asha")
    assert result["status"] == "rejected"
    assert status(1) == "draft"


def test_unknown_po_is_not_submitted():
    assert submit_po(99, "asha")["status"] == "not_submitted"


def test_graph_pauses_for_approval_and_nothing_is_submitted_while_waiting():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    graph = build_graph(SubmitLLM(), checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t1"}}
    result = graph.invoke({"messages": [("user", "submit PO 1")]}, cfg)
    assert result["__interrupt__"][0].value["po_id"] == 1
    assert status(1) == "draft"  # paused, not submitted


def test_human_denial_keeps_the_po_a_draft():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    answer, _ = ask("submit PO 1", llm=SubmitLLM(),
                    approve_fn=lambda req: {"approved": False, "reviewer": "asha"})
    assert status(1) == "draft"
    assert "did not approve" in answer
    assert "po_denied" in actions() and "po_submitted" not in actions()


def test_human_approval_submits_and_audit_trail_is_complete():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    answer, _ = ask("submit PO 1", llm=SubmitLLM(),
                    approve_fn=lambda req: {"approved": True, "reviewer": "asha"})
    assert status(1) == "submitted"
    trail = actions()
    assert trail == ["po_drafted", "po_submit_requested", "po_approved", "po_submitted"]


def test_model_supplied_approval_is_ignored():
    """Even if a decision-shaped value shows up without a reviewer name, nothing is submitted."""
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    graph = build_graph(SubmitLLM(), checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t2"}}
    graph.invoke({"messages": [("user", "submit")]}, cfg)
    graph.invoke(Command(resume={"approved": True}), cfg)  # no reviewer name
    assert status(1) == "draft"


def test_api_exposes_po_detail_and_audit_log():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    client = TestClient(api)
    po = client.get("/erp/purchase-orders/1").json()
    assert po["status"] == "draft" and po["lines"][0]["sku"] == "SKU-1001"
    assert client.get("/erp/purchase-orders/99").status_code == 404
    assert client.get("/erp/audit-log").json()[0]["action"] == "po_drafted"


def test_reviewer_sees_the_original_request_and_it_is_audited():
    draft_po(2, [{"sku": "SKU-1001", "qty": 10}])
    seen = {}

    def approve(request):
        seen.update(request)
        return {"approved": False, "reviewer": "asha"}

    ask("Please submit PO 1 for the bolts", llm=SubmitLLM(), approve_fn=approve)
    assert seen["user_request"] == "Please submit PO 1 for the bolts"
    entry = next(r for r in audit.recent(20) if r["action"] == "po_submit_requested")
    assert "Please submit PO 1 for the bolts" in entry["detail"]
