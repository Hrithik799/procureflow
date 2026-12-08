"""Agent tools. Reads are free; drafting is validated; SUBMITTING pauses the graph and waits for a
human decision. The model has no tool that approves, and cannot produce the human's answer."""
from langchain_core.tools import tool
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app import audit, po, queries


@tool
def get_low_stock_items() -> list[dict]:
    """List inventory items whose stock is below their reorder level,
    including the supplier name and whether that supplier is approved (1) or not (0)."""
    return queries.low_stock()


@tool
def get_item(sku: str) -> dict:
    """Look up one inventory item by SKU, e.g. 'SKU-1001'."""
    return queries.item(sku) or {"error": f"Unknown SKU {sku}"}


@tool
def search_inventory(query: str) -> list[dict]:
    """Find inventory items by name or SKU, e.g. 'industrial bearings' or 'M8'. Use this when the user
    names an item instead of giving a SKU. Returns every match with stock, cost and supplier."""
    return queries.search_items(query)


@tool
def list_suppliers(approved_only: bool = False) -> list[dict]:
    """List suppliers with rating and lead time. Set approved_only=true to hide unapproved ones."""
    return queries.suppliers(approved_only)


@tool
def list_customers() -> list[dict]:
    """List CRM customers with their segment."""
    return queries.customers()


@tool
def list_deals(stage: str | None = None) -> list[dict]:
    """List CRM deals, optionally filtered by stage
    (qualified, proposal, negotiation, won, lost)."""
    return queries.deals(stage)


READ_ONLY_TOOLS = [get_low_stock_items, get_item, search_inventory, list_suppliers, list_customers, list_deals]


class POLineInput(BaseModel):
    sku: str = Field(description="Inventory SKU, e.g. SKU-1001")
    qty: int = Field(description="Quantity to order: a positive whole number")


@tool
def suggest_reorder_quantities() -> list[dict]:
    """Suggested reorder quantities for all low-stock items, grouped by supplier.
    Use these numbers instead of calculating quantities yourself."""
    return po.suggest_reorders()


@tool
def draft_purchase_order(supplier_id: int, lines: list[POLineInput]) -> dict:
    """Create a DRAFT purchase order for ONE supplier. This does not submit or send anything.
    The draft is checked by validation rules; if it is rejected, the errors explain why."""
    return po.draft_po(supplier_id, [l if isinstance(l, dict) else l.model_dump() for l in lines])


@tool
def submit_purchase_order(po_id: int) -> dict:
    """Submit a DRAFT purchase order. A human reviewer is asked to approve first, and you
    cannot approve or bypass that step. If the reviewer declines, nothing is submitted."""
    preview, problem = po.precheck_submit(po_id)  # read-only; this code runs again on resume
    if problem:
        return problem
    decision = interrupt({
        "type": "approval_request", "po_id": po_id, "supplier": preview["supplier_name"],
        "total": preview["total"], "lines": preview["lines"],
    })
    reviewer = decision.get("reviewer") if isinstance(decision, dict) else None
    if not (isinstance(decision, dict) and decision.get("approved") is True and reviewer):
        audit.log(reviewer or "reviewer", "po_denied", {"po_id": po_id})
        return {"status": "not_submitted", "reason": "The human reviewer did not approve this purchase order."}
    audit.log(reviewer, "po_approved", {"po_id": po_id})
    return po.submit_po(po_id, approved_by=reviewer)


AGENT_TOOLS = READ_ONLY_TOOLS + [suggest_reorder_quantities, draft_purchase_order, submit_purchase_order]
