import os
import tempfile

os.environ["PROCUREFLOW_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

seed()
client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_low_stock_lists_items_below_reorder_level():
    items = client.get("/erp/inventory/low-stock").json()
    skus = {i["sku"] for i in items}
    assert {"SKU-1001", "SKU-2001", "SKU-3001", "SKU-4001"} <= skus
    assert all(i["stock"] < i["reorder_level"] for i in items)


def test_unapproved_supplier_is_flagged():
    items = client.get("/erp/inventory/low-stock").json()
    relay = next(i for i in items if i["sku"] == "SKU-4001")
    assert relay["supplier_approved"] == 0


def test_approved_only_filter():
    suppliers = client.get("/erp/suppliers?approved_only=true").json()
    assert all(s["approved"] == 1 for s in suppliers)


def test_unknown_sku_returns_404():
    assert client.get("/erp/inventory/NOPE").status_code == 404


def test_crm_deals_filter_by_stage():
    deals = client.get("/crm/deals?stage=negotiation").json()
    assert len(deals) == 1 and deals[0]["title"] == "Annual packaging supply"
