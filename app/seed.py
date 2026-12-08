"""Seed the simulated ERP/CRM with realistic demo data."""
from app.db import get_conn, init_db

SUPPLIERS = [
    (1, "Apex Industrial Supplies", 1, 4.6, 5),
    (2, "Bharat Fasteners Pvt Ltd", 1, 4.2, 7),
    (3, "Coastal Packaging Co", 1, 3.9, 10),
    (4, "Delta Electricals", 0, 2.8, 14),  # not approved: used to test validation
]

INVENTORY = [
    ("SKU-1001", "Hex bolt M8 (box of 100)", 12, 50, 420.0, 2),
    ("SKU-1002", "Steel washer M8 (box of 200)", 140, 60, 260.0, 2),
    ("SKU-2001", "Corrugated carton 40x30x30", 35, 100, 38.0, 3),
    ("SKU-2002", "Stretch film roll 500mm", 80, 40, 310.0, 3),
    ("SKU-3001", "Industrial bearing 6204", 8, 25, 540.0, 1),
    ("SKU-3002", "Lubricant grease 1kg", 60, 30, 690.0, 1),
    ("SKU-4001", "Relay 24V DC", 5, 20, 185.0, 4),
]

CUSTOMERS = [
    (1, "Sri Lakshmi Textiles", "mid-market"),
    (2, "Godavari Agro Foods", "enterprise"),
    (3, "Krishna Auto Components", "mid-market"),
    (4, "Amaravati Retail Mart", "small-business"),
]

DEALS = [
    (1, 1, "Annual packaging supply", "negotiation", 450000.0, "2026-12-12"),
    (2, 2, "Warehouse fasteners contract", "proposal", 820000.0, "2026-12-15"),
    (3, 3, "Bearing replenishment", "qualified", 260000.0, "2026-12-10"),
    (4, 4, "Stretch film trial order", "won", 48000.0, None),
    (5, 2, "Lubricant bulk order", "lost", 150000.0, None),
]


def seed(reset: bool = True) -> None:
    init_db()
    with get_conn() as conn:
        if reset:
            for table in ("audit_log", "po_lines", "purchase_orders",
                          "deals", "customers", "inventory", "suppliers"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")  # restart PO and audit numbering from 1
        conn.executemany("INSERT INTO suppliers VALUES (?,?,?,?,?)", SUPPLIERS)
        conn.executemany("INSERT INTO inventory VALUES (?,?,?,?,?,?)", INVENTORY)
        conn.executemany("INSERT INTO customers VALUES (?,?,?)", CUSTOMERS)
        conn.executemany("INSERT INTO deals VALUES (?,?,?,?,?,?)", DEALS)


if __name__ == "__main__":
    seed()
    print("Seeded simulated ERP/CRM data.")
