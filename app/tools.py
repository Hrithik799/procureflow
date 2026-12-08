"""Agent tools. Step 2 exposes READ-ONLY tools only; write tools arrive in steps 3-4
behind validation and human approval."""
from langchain_core.tools import tool

from app import queries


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
