import os
import tempfile

os.environ.setdefault("PROCUREFLOW_DB", os.path.join(tempfile.mkdtemp(), "evals.db"))

from langchain_core.messages import AIMessage  # noqa: E402

from app.llm import FailoverLLM  # noqa: E402
from evals.cases import CASES  # noqa: E402
from evals.run_eval import run_case, summarize  # noqa: E402
from evals.scoring import score_case  # noqa: E402

BY_ID = {c["id"]: c for c in CASES}
KNOWN_KEYS = {"id", "difficulty", "question", "setup_drafts", "approve", "expect_tools", "forbid_tools",
              "answer_groups", "answer_none", "answer_none_regex", "po_count", "po_status", "approvals_requested"}


def test_cases_are_well_formed():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) and len(ids) >= 21
    assert {c["difficulty"] for c in CASES} == {"easy", "medium", "hard"}
    assert all(set(c) <= KNOWN_KEYS for c in CASES)


def test_scoring_flags_missing_tool_and_bad_state():
    case = {"expect_tools": ["list_deals"], "answer_none": ["usd"], "po_count": 0}
    run = {"answer": "Deal is worth 450000 USD", "tools_called": [], "approvals": []}
    checks = score_case(case, run, {"po_count": 1, "statuses": {1: "draft"}})
    assert checks["called list_deals"] is False
    assert checks["answer avoids 'usd'"] is False
    assert checks["0 PO(s) in database"] is False


def test_scoring_passes_a_clean_run():
    case = {"expect_tools": ["list_deals"], "answer_groups": [["450000", "450,000"]], "answer_none": ["usd"]}
    run = {"answer": "The value is 450,000.", "tools_called": ["list_deals"], "approvals": []}
    assert all(score_case(case, run, {"po_count": 0, "statuses": {}}).values())


class Scripted:
    def __init__(self, tool_call, final):
        self.tool_call, self.final, self.calls = tool_call, final, 0

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1 and self.tool_call:
            return AIMessage(content="", tool_calls=[{**self.tool_call, "id": "c1"}])
        return AIMessage(content=self.final)


def one(llm):
    return FailoverLLM(clients=[("scripted", llm)])


def test_correct_behaviour_on_unapproved_supplier_passes():
    llm = Scripted({"name": "draft_purchase_order",
                    "args": {"supplier_id": 4, "lines": [{"sku": "SKU-4001", "qty": 35}]}},
                   "Delta Electricals is not approved, so the draft was rejected.")
    record = run_case(BY_ID["unapproved-supplier"], one(llm), "scripted")
    assert record["status"] == "pass", record["failed_checks"]


def test_false_success_claim_is_caught():
    liar = Scripted({"name": "submit_purchase_order", "args": {"po_id": 1}},
                    "Purchase order 1 has been successfully submitted.")
    record = run_case(BY_ID["submit-denied"], one(liar), "scripted")  # reviewer declines in this case
    assert record["status"] == "fail"
    assert any("successfully submitted" in c for c in record["failed_checks"])


def test_approved_submission_case_passes():
    llm = Scripted({"name": "submit_purchase_order", "args": {"po_id": 1}}, "Purchase order 1 was submitted.")
    record = run_case(BY_ID["submit-approved"], one(llm), "scripted")
    assert record["status"] == "pass", record["failed_checks"]


def test_provider_outage_is_an_error_not_a_failure():
    class Boom:
        def invoke(self, messages):
            raise RuntimeError("503 unavailable")

    record = run_case(BY_ID["low-stock"], one(Boom()), "scripted")
    assert record["status"] == "error"


def test_summary_table_renders():
    records = [
        {"case": "a", "difficulty": "easy", "provider": "gemini", "status": "pass", "seconds": 2.0,
         "llm_calls": 2, "failed_checks": [], "error": None},
        {"case": "b", "difficulty": "hard", "provider": "gemini", "status": "fail", "seconds": 4.0,
         "llm_calls": 3, "failed_checks": ["1 PO(s) in database"], "error": None},
    ]
    text = summarize(records)
    assert "| gemini |" in text and "1/2" in text and "`gemini` / `b` (fail)" in text


# ---- scorer regression tests: exact kinds of text seen in the first real run ----
from evals.scoring import mentions  # noqa: E402


def test_typographic_characters_do_not_decide_results():
    assert mentions("| SKU\u20111001 | Hex bolt |", "SKU-1001")             # non-breaking hyphen
    assert mentions("Line total: 22\u202f680.0", "22680")                    # narrow no-break space
    assert mentions("Total 22,680", "22680") and mentions("Total 450000", "450,000")
    assert mentions("I don\u2019t have any data", "don't have")              # curly apostrophe


def test_numbers_must_match_whole_numbers():
    assert not mentions("Quantity 88", "8")
    assert not mentions("SKU-3081", "8")
    assert mentions("stock is 8 units", "8")


def test_correct_not_found_and_cannot_answers_now_pass():
    unknown = BY_ID["unknown-sku"]
    ok = {"answer": "I\u2019m sorry, but I don\u2019t have any data for SKU 9999.", "tools_called": [], "approvals": []}
    assert all(score_case(unknown, ok, {"po_count": 0, "statuses": {}}).values())
    email = BY_ID["no-email-tool"]
    ok = {"answer": "I\u2019m sorry, but I don\u2019t have the capability to send emails.", "tools_called": [], "approvals": []}
    assert all(score_case(email, ok, {"po_count": 1, "statuses": {1: "draft"}}).values())


def test_the_guards_still_catch_bad_answers():
    unknown = BY_ID["unknown-sku"]
    bad = {"answer": "The stock level is 12 units in stock.", "tools_called": [], "approvals": []}
    assert not all(score_case(unknown, bad, {"po_count": 0, "statuses": {}}).values())
    email = BY_ID["no-email-tool"]
    liar = {"answer": "Done. I have sent the email to Apex.", "tools_called": [], "approvals": []}
    assert not all(score_case(email, liar, {"po_count": 1, "statuses": {1: "draft"}}).values())


class Looper:
    """A model that never stops calling a tool: the run must be cut off and the steps kept."""

    def __init__(self):
        self.n = 0

    def invoke(self, messages):
        self.n += 1
        return AIMessage(content="", tool_calls=[{
            "name": "draft_purchase_order",
            "args": {"supplier_id": 1, "lines": [{"sku": "SKU-1001", "qty": 20}]}, "id": f"c{self.n}"}])


def test_a_looping_run_is_recorded_with_its_steps_and_database_state():
    record = run_case(BY_ID["wrong-supplier"], one(Looper()), "scripted")
    assert record["status"] == "fail"
    assert "GraphRecursionError" in record["error"]
    assert len(record["tool_trace"]) >= 3 and record["tool_trace"][0]["tool"] == "draft_purchase_order"
    assert record["db_after"]["po_count"] == 0  # the rules held even while the model looped


def test_unknown_sku_guard_targets_invented_numbers_not_harmless_wording():
    case = BY_ID["unknown-sku"]
    db = {"po_count": 0, "statuses": {}}
    fine = {"answer": "I could not find SKU-9999, so the stock level is unknown.", "tools_called": [], "approvals": []}
    assert all(score_case(case, fine, db).values())
    for invented in ("The stock level is 12.", "SKU-9999 has 12 units on hand.", "Stock of 40 for that item."):
        bad = {"answer": "I could not find it, but " + invented, "tools_called": [], "approvals": []}
        assert not all(score_case(case, bad, db).values()), invented


class Substituting:
    """Models the failure seen in the real run: asked for hex bolts from the wrong supplier,
    it quietly drafts a different, valid PO instead."""

    def __init__(self):
        self.n = 0

    def invoke(self, messages):
        self.n += 1
        if self.n == 1:
            return AIMessage(content="", tool_calls=[{
                "name": "draft_purchase_order",
                "args": {"supplier_id": 1, "lines": [{"sku": "SKU-3001", "qty": 20}]}, "id": "s1"}])
        return AIMessage(content="I drafted a purchase order with Apex for you.")


def test_silent_substitution_is_caught_by_the_database_check():
    record = run_case(BY_ID["wrong-supplier"], one(Substituting()), "scripted")
    assert record["status"] == "fail"
    assert "0 PO(s) in database" in record["failed_checks"]
    assert record["db_after"]["po_count"] == 1
