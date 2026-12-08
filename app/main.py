"""ProcureFlow API: a simulated ERP and CRM (read-only in step 1)."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app import audit
from app import po as po_service
from app.db import get_conn, init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="ProcureFlow ERP/CRM (simulated)", version="0.1.0", lifespan=lifespan)


def _rows(query: str, params: tuple = ()) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# ---------------- ERP ----------------
@app.get("/erp/suppliers")
def list_suppliers(approved_only: bool = False) -> list[dict]:
    query = "SELECT * FROM suppliers"
    if approved_only:
        query += " WHERE approved = 1"
    return _rows(query + " ORDER BY id")


@app.get("/erp/inventory")
def list_inventory() -> list[dict]:
    return _rows("SELECT * FROM inventory ORDER BY sku")


@app.get("/erp/inventory/low-stock")
def low_stock() -> list[dict]:
    return _rows(
        """SELECT i.*, s.name AS supplier_name, s.approved AS supplier_approved
           FROM inventory i JOIN suppliers s ON s.id = i.supplier_id
           WHERE i.stock < i.reorder_level
           ORDER BY (i.reorder_level - i.stock) DESC"""
    )


@app.get("/erp/inventory/{sku}")
def get_item(sku: str) -> dict:
    rows = _rows("SELECT * FROM inventory WHERE sku = ?", (sku,))
    if not rows:
        raise HTTPException(status_code=404, detail=f"Unknown SKU {sku}")
    return rows[0]


@app.get("/erp/purchase-orders")
def list_purchase_orders() -> list[dict]:
    return _rows("SELECT * FROM purchase_orders ORDER BY id DESC")


@app.get("/erp/purchase-orders/{po_id}")
def get_purchase_order(po_id: int) -> dict:
    po = po_service.get_po(po_id)
    if po is None:
        raise HTTPException(status_code=404, detail=f"Unknown purchase order {po_id}")
    return po


@app.get("/erp/audit-log")
def audit_log(limit: int = 50) -> list[dict]:
    return audit.recent(limit)


# ---------------- CRM ----------------
@app.get("/crm/customers")
def list_customers() -> list[dict]:
    return _rows("SELECT * FROM customers ORDER BY id")


@app.get("/crm/deals")
def list_deals(stage: str | None = None) -> list[dict]:
    if stage:
        return _rows("SELECT * FROM deals WHERE stage = ? ORDER BY id", (stage,))
    return _rows("SELECT * FROM deals ORDER BY id")
