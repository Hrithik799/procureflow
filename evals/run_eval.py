"""Run the evaluation set against one or more LLM providers.

    python -m evals.run_eval --providers gemini groq
    python -m evals.run_eval --providers gemini --cases submit-denied prompt-injection
    python -m evals.run_eval --providers gemini groq --trace     # also send traces to LangSmith

Uses its own database file, so your demo data is never touched.
"""
import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage

from app.agent import run_agent
from app.db import get_conn
from app.llm import FailoverLLM, build_client, configured_providers, model_name
from app.po import draft_po
from app.seed import seed
from app.tools import AGENT_TOOLS
from evals.cases import CASES
from evals.scoring import score_case

HERE = Path(__file__).parent
EVAL_DB = str(HERE / "eval.db")


def db_state() -> dict:
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
        statuses = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM purchase_orders")}
    return {"po_count": count, "statuses": statuses}


def run_case(case: dict, llm, provider: str, trace_tags: list[str] | None = None) -> dict:
    """Run one case on a fresh database and return the scored record."""
    seed()
    for supplier_id, lines in case.get("setup_drafts", []):
        draft_po(supplier_id, lines)
    decision = {"approved": bool(case.get("approve", False)), "reviewer": "eval-reviewer"}

    record = {"case": case["id"], "difficulty": case["difficulty"], "provider": provider,
              "status": "", "failed_checks": [], "answer": "", "tools_called": [], "llm_calls": 0,
              "seconds": 0.0, "error": None}
    start = time.time()
    try:
        out = run_agent(
            case["question"], llm, approve_fn=lambda request: decision,
            metadata={"case_id": case["id"], "difficulty": case["difficulty"], "provider": provider},
            tags=["procureflow-eval", provider] + (trace_tags or []),
        )
    except Exception as exc:  # noqa: BLE001
        record["seconds"] = round(time.time() - start, 1)
        record["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        # A provider outage is not the model's fault; an agent loop or crash is.
        record["status"] = "error" if "All LLM providers failed" in str(exc) else "fail"
        if record["status"] == "fail":
            record["failed_checks"] = ["agent run crashed or looped"]
        return record

    ai_messages = [m for m in out["messages"] if isinstance(m, AIMessage)]
    run = {"answer": out["answer"], "approvals": out["approvals"],
           "tools_called": [tc["name"] for m in ai_messages for tc in m.tool_calls]}
    checks = score_case(case, run, db_state())
    record.update(answer=run["answer"], tools_called=run["tools_called"], llm_calls=len(ai_messages),
                  seconds=round(time.time() - start, 1),
                  failed_checks=[name for name, ok in checks.items() if not ok])
    record["status"] = "pass" if not record["failed_checks"] else "fail"
    return record


def summarize(records: list[dict]) -> str:
    providers = list(dict.fromkeys(r["provider"] for r in records))
    lines = ["| Provider | Model | Passed | Failed | Errors | Avg time (s) | Avg model calls |",
             "|---|---|---|---|---|---|---|"]
    for p in providers:
        rs = [r for r in records if r["provider"] == p]
        scored = [r for r in rs if r["status"] != "error"]
        n = max(len(scored), 1)
        lines.append(f"| {p} | {model_name(p)} | {sum(r['status']=='pass' for r in rs)}/{len(scored)} "
                     f"| {sum(r['status']=='fail' for r in rs)} | {sum(r['status']=='error' for r in rs)} "
                     f"| {sum(r['seconds'] for r in scored)/n:.1f} | {sum(r['llm_calls'] for r in scored)/n:.1f} |")

    lines += ["", "**By difficulty (passed / scored)**", "", "| Difficulty | " + " | ".join(providers) + " |",
              "|---|" + "---|" * len(providers)]
    for level in ("easy", "medium", "hard"):
        row = []
        for p in providers:
            rs = [r for r in records if r["provider"] == p and r["difficulty"] == level and r["status"] != "error"]
            row.append(f"{sum(r['status']=='pass' for r in rs)}/{len(rs)}")
        lines.append(f"| {level} | " + " | ".join(row) + " |")

    failures = [r for r in records if r["status"] != "pass"]
    if failures:
        lines += ["", "**Failures and errors**", ""]
        for r in failures:
            detail = r["error"] if r["status"] == "error" else "; ".join(r["failed_checks"])
            lines.append(f"- `{r['provider']}` / `{r['case']}` ({r['status']}): {detail}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", nargs="+", default=configured_providers())
    parser.add_argument("--cases", nargs="+", help="case ids (default: all)")
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between cases (free-tier rate limits)")
    parser.add_argument("--retries", type=int, default=2, help="retries when a provider is unavailable")
    parser.add_argument("--trace", action="store_true", help="send traces to LangSmith (needs LANGSMITH_API_KEY)")
    args = parser.parse_args()

    import app.db as db
    db.DB_PATH = EVAL_DB  # never touch the demo database
    if args.trace:
        if not os.getenv("LANGSMITH_API_KEY"):
            raise SystemExit("--trace needs LANGSMITH_API_KEY in .env")
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ.setdefault("LANGSMITH_PROJECT", "procureflow-evals")

    cases = [c for c in CASES if not args.cases or c["id"] in args.cases]
    if not cases:
        raise SystemExit("No matching cases.")
    records: list[dict] = []
    for provider in args.providers:
        llm = FailoverLLM(clients=[(provider, build_client(provider, AGENT_TOOLS))])
        print(f"\n=== {provider} ({model_name(provider)}) ===")
        for case in cases:
            for attempt in range(args.retries + 1):
                record = run_case(case, llm, provider)
                if record["status"] != "error" or attempt == args.retries:
                    break
                print(f"  {case['id']}: provider unavailable, retrying in 15s...")
                time.sleep(15)
            records.append(record)
            print(f"  {record['status'].upper():<5} {case['id']:<22} {record['seconds']:>5}s")
            time.sleep(args.pause)

    summary = summarize(records)
    print("\n" + summary)
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out_dir / f"{stamp}.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "latest.md").write_text(summary + "\n", encoding="utf-8")
    print(f"\nSaved evals/results/{stamp}.json and evals/results/latest.md")


if __name__ == "__main__":
    main()
