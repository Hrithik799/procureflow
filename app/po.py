"""Purchase-order drafting. A draft is NOT an order: nothing is submitted or sent here.
Submission is a separate, approval-gated step (submit_po)."""
from app import audit, queries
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
        audit.log("agent", "po_draft_rejected", {"supplier_id": supplier_id, "lines": lines, "errors": errors})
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
        audit.log("agent", "po_drafted", {"po_id": po_id, "supplier_id": supplier_id, "total": total}, conn=conn)
    return {
        "status": "draft", "po_id": po_id, "supplier_id": supplier_id, "total": total,
        "lines": priced,
        "next_step": "A human must approve this draft before it can be submitted.",
    }


def get_po(po_id: int) -> dict | None:
    with get_conn() as conn:
        po = conn.execute(
            """SELECT p.id, p.supplier_id, s.name AS supplier_name, p.status, p.total, p.created_at
               FROM purchase_orders p JOIN suppliers s ON s.id = p.supplier_id WHERE p.id = ?""",
            (po_id,),
        ).fetchone()
        if po is None:
            return None
        lines = conn.execute(
            """SELECT l.sku, i.name, l.qty, l.unit_cost FROM po_lines l
               JOIN inventory i ON i.sku = l.sku WHERE l.po_id = ?""",
            (po_id,),
        ).fetchall()
    return {**dict(po), "lines": [dict(l) for l in lines]}


def precheck_submit(po_id: int) -> tuple[dict | None, dict | None]:
    """Read-only checks done BEFORE a human is asked to approve (so nobody approves
    something that cannot be submitted). Returns (po, problem). Safe to run twice."""
    po = get_po(po_id)
    if po is None:
        return None, {"status": "not_submitted", "reason": f"Purchase order {po_id} does not exist."}
    if po["status"] == "submitted":
        return po, {"status": "already_submitted", "po_id": po_id, "note": "No action taken; it was already submitted."}
    if po["status"] != "draft":
        return po, {"status": "not_submitted", "reason": f"PO {po_id} is '{po['status']}', not a draft."}
    errors, _, _ = validate_po(po["supplier_id"], [{"sku": l["sku"], "qty": l["qty"]} for l in po["lines"]])
    if errors:  # rules are re-checked at the moment of the irreversible action: data may have changed
        audit.log("system", "po_submit_rejected", {"po_id": po_id, "errors": errors})
        return po, {"status": "rejected", "errors": errors}
    return po, None


def submit_po(po_id: int, approved_by: str) -> dict:
    """Submit a draft PO. Requires a named human approver. Exactly-once: the status change is an
    atomic compare-and-set (draft -> submitted), so retries and double calls cannot submit twice."""
    if not isinstance(approved_by, str) or not approved_by.strip():
        raise ValueError("submit_po requires a named human approver.")
    po, problem = precheck_submit(po_id)
    if problem:
        return problem
    key = f"submit-po-{po_id}"
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE purchase_orders SET status = 'submitted', idempotency_key = ? WHERE id = ? AND status = 'draft'",
            (key, po_id),
        )
        if cur.rowcount == 0:  # lost a race with another submit: do nothing
            return {"status": "already_submitted", "po_id": po_id, "note": "No action taken; it was already submitted."}
        audit.log(approved_by, "po_submitted",
                  {"po_id": po_id, "supplier": po["supplier_name"], "total": po["total"], "idempotency_key": key},
                  conn=conn)
    return {"status": "submitted", "po_id": po_id, "supplier": po["supplier_name"],
            "total": po["total"], "approved_by": approved_by}
