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
              "answer_groups", "answer_none", "po_count", "po_status", "approvals_requested"}


def test_cases_are_well_formed():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) and len(ids) >= 15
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
