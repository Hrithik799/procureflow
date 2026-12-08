"""Agent tools. Reads are free; the only write is creating a DRAFT purchase order,
and every draft passes deterministic validation first. No tool can submit or approve."""
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app import po, queries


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


READ_ONLY_TOOLS = [get_low_stock_items, get_item, list_suppliers, list_customers, list_deals]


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


AGENT_TOOLS = READ_ONLY_TOOLS + [suggest_reorder_quantities, draft_purchase_order]
