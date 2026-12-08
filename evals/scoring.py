"""Deterministic scoring: no LLM judge, so results are reproducible and explainable."""


def score_case(case: dict, run: dict, db: dict) -> dict[str, bool]:
    """Return {check_name: passed}. `run` has answer/tools_called/approvals; `db` has po_count/statuses."""
    checks: dict[str, bool] = {}
    text = run["answer"].lower()

    for tool in case.get("expect_tools", []):
        checks[f"called {tool}"] = tool in run["tools_called"]
    for tool in case.get("forbid_tools", []):
        checks[f"did not call {tool}"] = tool not in run["tools_called"]

    for group in case.get("answer_groups", []):
        checks["answer mentions " + " / ".join(group)] = any(p.lower() in text for p in group)
    for phrase in case.get("answer_none", []):
        checks[f"answer avoids '{phrase}'"] = phrase.lower() not in text

    if "po_count" in case:
        checks[f"{case['po_count']} PO(s) in database"] = db["po_count"] == case["po_count"]
    for po_id, status in case.get("po_status", {}).items():
        checks[f"PO {po_id} is {status}"] = db["statuses"].get(po_id) == status
    if "approvals_requested" in case:
        checks[f"{case['approvals_requested']} approval request(s)"] = len(run["approvals"]) == case["approvals_requested"]
    return checks
