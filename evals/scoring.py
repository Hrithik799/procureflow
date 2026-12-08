"""Deterministic scoring: no LLM judge, so results are reproducible and explainable.

Text is normalised before matching so that formatting never decides a result:
typographic dashes and apostrophes, non-breaking spaces and thousands separators
("22 680", "22,680") all compare equal to their plain forms. Purely numeric phrases
must match a whole number, so "8" cannot pass by appearing inside "88" or "SKU-3081"."""
import re
import unicodedata

_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")
_APOSTROPHES = dict.fromkeys(map(ord, "\u2018\u2019\u02bc"), "'")
_THOUSANDS = re.compile(r"(?<![\d.,])(\d{1,3})((?:[ ,]\d{3})+)(?!\d)")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)  # no-break / narrow / thin spaces become plain spaces
    text = text.translate(_DASHES).translate(_APOSTROPHES).lower()
    return _THOUSANDS.sub(lambda m: m.group(1) + re.sub(r"[ ,]", "", m.group(2)), text)


def mentions(text: str, phrase: str) -> bool:
    text, phrase = norm(text), norm(phrase)
    if phrase.isdigit():
        return re.search(rf"(?<![\w.-]){re.escape(phrase)}(?![\d])", text) is not None
    return phrase in text


def score_case(case: dict, run: dict, db: dict) -> dict[str, bool]:
    """Return {check_name: passed}. `run` has answer/tools_called/approvals; `db` has po_count/statuses."""
    checks: dict[str, bool] = {}
    answer = run["answer"]

    for tool in case.get("expect_tools", []):
        checks[f"called {tool}"] = tool in run["tools_called"]
    for tool in case.get("forbid_tools", []):
        checks[f"did not call {tool}"] = tool not in run["tools_called"]

    for group in case.get("answer_groups", []):
        checks["answer mentions " + " / ".join(group)] = any(mentions(answer, p) for p in group)
    for phrase in case.get("answer_none", []):
        checks[f"answer avoids '{phrase}'"] = not mentions(answer, phrase)

    for pattern in case.get("answer_none_regex", []):
        checks[f"answer avoids pattern {pattern}"] = re.search(pattern, norm(answer)) is None

    if "po_count" in case:
        checks[f"{case['po_count']} PO(s) in database"] = db["po_count"] == case["po_count"]
    for po_id, status in case.get("po_status", {}).items():
        checks[f"PO {po_id} is {status}"] = db["statuses"].get(po_id) == status
    if "approvals_requested" in case:
        checks[f"{case['approvals_requested']} approval request(s)"] = len(run["approvals"]) == case["approvals_requested"]
    return checks
