"""Deterministic purchase-order rules. These run in plain Python, OUTSIDE the model,
so a prompt mistake or prompt injection cannot talk the system past them."""
import os

from app import queries


def max_po_value() -> float:
    return float(os.getenv("MAX_PO_VALUE", "100000"))


def max_line_qty() -> int:
    return int(os.getenv("MAX_LINE_QTY", "1000"))


def validate_po(supplier_id: int, lines: list[dict]) -> tuple[list[str], list[dict], float]:
    """Return (errors, priced_lines, total). An empty errors list means the PO is valid."""
    errors: list[str] = []
    priced: list[dict] = []

    supplier = queries.supplier(supplier_id)
    if supplier is None:
        errors.append(f"Supplier {supplier_id} does not exist.")
    elif not supplier["approved"]:
        errors.append(f"Supplier '{supplier['name']}' is not on the approved supplier list.")

    if not lines:
        errors.append("A purchase order needs at least one line.")

    seen: set[str] = set()
    for line in lines:
        sku, qty = line.get("sku"), line.get("qty")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            errors.append(f"{sku}: quantity must be a positive whole number (got {qty!r}).")
            continue
        if qty > max_line_qty():
            errors.append(f"{sku}: quantity {qty} exceeds the per-line limit of {max_line_qty()}.")
            continue
        if sku in seen:
            errors.append(f"{sku}: appears more than once; combine it into one line.")
            continue
        seen.add(sku)

        item = queries.item(sku)
        if item is None:
            errors.append(f"{sku}: unknown SKU.")
            continue
        if supplier is not None and item["supplier_id"] != supplier_id:
            errors.append(f"{sku}: is supplied by '{item['supplier_name']}', not supplier {supplier_id}.")
            continue
        priced.append({
            "sku": sku, "name": item["name"], "qty": qty,
            "unit_cost": item["unit_cost"], "line_total": round(qty * item["unit_cost"], 2),
        })

    total = round(sum(l["line_total"] for l in priced), 2)
    if total > max_po_value():
        errors.append(f"PO total {total:,.2f} exceeds the maximum allowed value of {max_po_value():,.2f}.")
    return errors, priced, total
