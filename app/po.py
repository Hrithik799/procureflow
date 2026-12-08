"""Purchase-order drafting. A draft is NOT an order: nothing is submitted or sent here.
Submission requires human approval (step 4)."""
from app import queries
from app.db import get_conn
from app.validation import validate_po


def suggest_reorders() -> list[dict]:
    """Suggested quantities, computed in code (models are unreliable at arithmetic).
    Rule: order back up to 2x the reorder level. Grouped per supplier, since a PO has one supplier."""
    groups: dict[int, dict] = {}
    for item in queries.low_stock():
        qty = item["reorder_level"] * 2 - item["stock"]
        g = groups.setdefault(item["supplier_id"], {
            "supplier_id": item["supplier_id"],
            "supplier_name": item["supplier_name"],
            "supplier_approved": item["supplier_approved"],
            "items": [],
            "estimated_total": 0.0,
        })
        g["items"].append({
            "sku": item["sku"], "name": item["name"], "stock": item["stock"],
            "reorder_level": item["reorder_level"], "suggested_qty": qty,
            "unit_cost": item["unit_cost"],
        })
        g["estimated_total"] = round(g["estimated_total"] + qty * item["unit_cost"], 2)
    return list(groups.values())


def _find_identical_draft(conn, supplier_id: int, lines: list[dict]) -> dict | None:
    wanted = {(l["sku"], l["qty"]) for l in lines}
    for po in conn.execute(
        "SELECT id, total FROM purchase_orders WHERE supplier_id = ? AND status = 'draft'", (supplier_id,)
    ).fetchall():
        existing = {(r["sku"], r["qty"]) for r in conn.execute(
            "SELECT sku, qty FROM po_lines WHERE po_id = ?", (po["id"],)).fetchall()}
        if existing == wanted:
            return {"po_id": po["id"], "total": po["total"]}
    return None


def draft_po(supplier_id: int, lines: list[dict]) -> dict:
    errors, priced, total = validate_po(supplier_id, lines)
    if errors:
        return {"status": "rejected", "errors": errors}

    with get_conn() as conn:
        dup = _find_identical_draft(conn, supplier_id, priced)
        if dup:
            return {"status": "draft", "po_id": dup["po_id"], "total": dup["total"],
                    "note": "An identical draft already existed, so no new draft was created."}
        cur = conn.execute(
            "INSERT INTO purchase_orders (supplier_id, status, total) VALUES (?, 'draft', ?)",
            (supplier_id, total),
        )
        po_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO po_lines (po_id, sku, qty, unit_cost) VALUES (?, ?, ?, ?)",
            [(po_id, l["sku"], l["qty"], l["unit_cost"]) for l in priced],
        )
    return {
        "status": "draft", "po_id": po_id, "supplier_id": supplier_id, "total": total,
        "lines": priced,
        "next_step": "A human must approve this draft before it can be submitted. Approval is not available yet.",
    }
