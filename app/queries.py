"""Read-only ERP/CRM queries shared by the agent tools."""
from app.db import get_conn


def _rows(query: str, params: tuple = ()) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def low_stock() -> list[dict]:
    return _rows(
        """SELECT i.sku, i.name, i.stock, i.reorder_level, i.unit_cost, i.supplier_id,
                  s.name AS supplier_name, s.approved AS supplier_approved
           FROM inventory i JOIN suppliers s ON s.id = i.supplier_id
           WHERE i.stock < i.reorder_level
           ORDER BY (i.reorder_level - i.stock) DESC"""
    )


def item(sku: str) -> dict | None:
    rows = _rows(
        """SELECT i.*, s.name AS supplier_name, s.approved AS supplier_approved
           FROM inventory i JOIN suppliers s ON s.id = i.supplier_id
           WHERE i.sku = ?""",
        (sku,),
    )
    return rows[0] if rows else None


def supplier(supplier_id: int) -> dict | None:
    rows = _rows("SELECT * FROM suppliers WHERE id = ?", (supplier_id,))
    return rows[0] if rows else None


def suppliers(approved_only: bool = False) -> list[dict]:
    q = "SELECT * FROM suppliers"
    if approved_only:
        q += " WHERE approved = 1"
    return _rows(q + " ORDER BY id")


def customers() -> list[dict]:
    return _rows("SELECT * FROM customers ORDER BY id")


def deals(stage: str | None = None) -> list[dict]:
    q = """SELECT d.id, c.name AS customer, d.title, d.stage, d.value, d.next_followup
           FROM deals d JOIN customers c ON c.id = d.customer_id"""
    if stage:
        return _rows(q + " WHERE d.stage = ? ORDER BY d.id", (stage,))
    return _rows(q + " ORDER BY d.id")


def search_items(query: str, limit: int = 10) -> list[dict]:
    """Find inventory items by name or SKU. Every word in the query must appear in the item's name or SKU
    (a trailing 's' is ignored, so 'bearings' finds 'bearing')."""
    words = [w.rstrip("s") for w in query.lower().split() if w.strip()]
    if not words:
        return []
    rows = _rows(
        """SELECT i.sku, i.name, i.stock, i.reorder_level, i.unit_cost, i.supplier_id,
                  s.name AS supplier_name, s.approved AS supplier_approved
           FROM inventory i JOIN suppliers s ON s.id = i.supplier_id ORDER BY i.sku"""
    )
    return [r for r in rows if all(w in f"{r['name']} {r['sku']}".lower() for w in words)][:limit]
