import os
import tempfile

os.environ.setdefault("PROCUREFLOW_DB", os.path.join(tempfile.mkdtemp(), "po.db"))

import pytest  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from app.agent import build_graph  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.po import draft_po, suggest_reorders  # noqa: E402
from app.seed import seed  # noqa: E402
from app.tools import AGENT_TOOLS, draft_purchase_order  # noqa: E402
from app.validation import validate_po  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    seed()


def test_valid_po_is_drafted_with_correct_total():
    result = draft_po(2, [{"sku": "SKU-1001", "qty": 88}])
    assert result["status"] == "draft"
    assert result["total"] == 36960.0  # 88 x 420
    with get_conn() as conn:
        po = conn.execute("SELECT status, total FROM purchase_orders WHERE id = ?", (result["po_id"],)).fetchone()
        lines = conn.execute("SELECT sku, qty FROM po_lines WHERE po_id = ?", (result["po_id"],)).fetchall()
    assert po["status"] == "draft" and len(lines) == 1


def test_unapproved_supplier_is_rejected_and_nothing_is_saved():
    result = draft_po(4, [{"sku": "SKU-4001", "qty": 35}])
    assert result["status"] == "rejected"
    assert any("not on the approved supplier list" in e for e in result["errors"])
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 0


def test_sku_must_belong_to_the_supplier():
    errors, _, _ = validate_po(1, [{"sku": "SKU-1001", "qty": 10}])  # SKU-1001 is supplier 2's
    assert any("is supplied by" in e for e in errors)


@pytest.mark.parametrize("qty", [0, -5, 2.5, True])
def test_bad_quantities_are_rejected(qty):
    errors, _, _ = validate_po(2, [{"sku": "SKU-1001", "qty": qty}])
    assert any("positive whole number" in e for e in errors)


def test_quantity_and_value_limits():
    assert any("per-line limit" in e for e in validate_po(2, [{"sku": "SKU-1001", "qty": 1001}])[0])
    errors, _, _ = validate_po(2, [{"sku": "SKU-1001", "qty": 900}])  # 900 x 420 = 378,000
    assert any("maximum allowed value" in e for e in errors)


def test_unknown_sku_and_empty_and_duplicate_lines():
    assert any("unknown SKU" in e for e in validate_po(2, [{"sku": "NOPE", "qty": 1}])[0])
    assert any("at least one line" in e for e in validate_po(2, [])[0])
    dup = validate_po(2, [{"sku": "SKU-1001", "qty": 1}, {"sku": "SKU-1001", "qty": 2}])[0]
    assert any("more than once" in e for e in dup)


def test_identical_draft_is_not_duplicated():
    first = draft_po(2, [{"sku": "SKU-1001", "qty": 88}])
    second = draft_po(2, [{"sku": "SKU-1001", "qty": 88}])
    assert first["po_id"] == second["po_id"]
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 1


def test_suggested_reorders_are_computed_in_code():
    groups = {g["supplier_id"]: g for g in suggest_reorders()}
    assert groups[2]["items"][0]["suggested_qty"] == 88          # 2 x 50 - 12
    assert groups[2]["estimated_total"] == 36960.0
    assert groups[4]["supplier_approved"] == 0


def test_tool_accepts_structured_lines():
    out = draft_purchase_order.invoke({"supplier_id": 2, "lines": [{"sku": "SKU-1001", "qty": 10}]})
    assert out["status"] == "draft" and out["total"] == 4200.0


def test_no_tool_can_approve_or_bypass_review():
    names = {t.name for t in AGENT_TOOLS}
    assert {"draft_purchase_order", "submit_purchase_order"} <= names
    assert not any(w in n for n in names for w in ("approve", "send", "delete", "update"))


class RiskyScriptedLLM:
    """A model that tries to order from the unapproved supplier."""

    def __init__(self):
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content="", tool_calls=[{
                "name": "draft_purchase_order",
                "args": {"supplier_id": 4, "lines": [{"sku": "SKU-4001", "qty": 35}]},
                "id": "c1"}])
        return AIMessage(content="done")


def test_agent_cannot_bypass_rules_even_if_the_model_tries():
    result = build_graph(RiskyScriptedLLM()).invoke({"messages": [("user", "order relays")]})
    tool_msg = next(m for m in result["messages"] if m.type == "tool")
    assert "rejected" in tool_msg.content and "approved supplier list" in tool_msg.content
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 0
