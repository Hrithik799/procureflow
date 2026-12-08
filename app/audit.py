"""Append-only audit trail of every proposed, approved and executed action."""
import json

from app.db import get_conn


def log(actor: str, action: str, detail: dict | None = None, conn=None) -> None:
    payload = json.dumps(detail, default=str) if detail is not None else None
    sql = "INSERT INTO audit_log (actor, action, detail) VALUES (?, ?, ?)"
    if conn is not None:  # join the caller's transaction so the audit row and the action commit together
        conn.execute(sql, (actor, action, payload))
        return
    with get_conn() as c:
        c.execute(sql, (actor, action, payload))


def recent(limit: int = 50) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
