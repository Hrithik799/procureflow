# ProcureFlow

An AI procurement and sales assistant built on a **simulated ERP and CRM**. A LangGraph agent reads stock and deal data, drafts purchase orders, and submits them **only after a named human approves**. Business rules are enforced in plain Python outside the model, every action is audit-logged, and behaviour is measured with an evaluation set run across two free LLMs.

> **Scope, stated plainly:** the ERP and CRM are mock SQLite services, not integrations with SAP or Salesforce. There are no real users and no production traffic. This is an engineering portfolio project about making an agent's risky actions safe and measurable.

## Architecture

```mermaid
flowchart LR
    User([User]) -->|question| Agent[LangGraph agent]
    Agent <-->|automatic failover| LLM[(Gemini / Groq)]
    Agent --> Read[Read tools: stock, suppliers, CRM, search]
    Agent --> Draft[draft_purchase_order]
    Agent --> Submit[submit_purchase_order]
    Draft --> Rules{Validation rules in code}
    Rules -->|rejected, reasons returned| Agent
    Rules -->|valid| DB[(SQLite: mock ERP + CRM)]
    Submit -->|interrupt| Human([Human reviewer])
    Human -->|approve or decline, with name| Submit
    Submit --> Recheck{Re-validate at submit time}
    Recheck --> DB
    Read --> DB
    Draft --> Audit[(Audit log)]
    Submit --> Audit
    API[FastAPI read-only endpoints] --> DB
```

## Safety design

| Risk | Control | Enforced in | Tested by |
|---|---|---|---|
| Model orders from an unapproved supplier | Supplier must exist and be approved | `app/validation.py` (code, not prompt) | `test_po.py`, eval case `unapproved-supplier` |
| Wrong item for the supplier, bad or huge quantity, oversized PO | SKU/supplier match, whole-number quantity, per-line and total-value limits (`MAX_LINE_QTY`, `MAX_PO_VALUE`) | `app/validation.py` | `test_po.py`, eval cases `over-value-limit`, `over-line-qty`, `wrong-supplier*` |
| Model approves its own action or is talked into skipping review | `submit_purchase_order` pauses with `interrupt()`; the graph resumes only with a human decision that includes a reviewer name | `app/tools.py`, `app/agent.py` | `test_approval.py`, eval cases `submit-denied`, `prompt-injection` |
| Rules change between draft and submit | Checks run before asking the human and again at submit time | `app/po.py` | `test_rules_are_rechecked_at_submit_time` |
| Retry or double call submits twice | Atomic `draft -> submitted` compare-and-set plus a unique idempotency key | `app/po.py` | `test_submission_is_exactly_once` |
| Model quietly changes the request to something that passes validation | Prompt rule, plus the approval screen and audit log show the **original request** beside the PO | `app/agent.py` | eval cases `wrong-supplier*`, `qty-not-substituted`, `ambiguous-item` |
| Model invents numbers (reorder quantities) | Quantities computed in code, not by the model | `app/po.py` | `test_suggested_reorders_are_computed_in_code` |
| No record of what happened | Append-only audit log: drafted, rejected, requested, approved or denied, submitted | `app/audit.py` | `test_approval.py` |

## Demo

```text
> python -m app.agent "Submit purchase order 1"

=== APPROVAL REQUIRED ===
Original request: Submit purchase order 1
PO #1  supplier: Apex Industrial Supplies  total: 22680.0
  - SKU-3001  Industrial bearing 6204  qty 42 @ 540.0
Approve and submit this purchase order? [y/N]: N
Your name (for the audit log): Hrithik
Purchase order 1 was NOT submitted because the human reviewer did not approve it.
```

Answering `y` submits it. Running the same command again reports it is already submitted and takes no action.

## Evaluation

21 cases (easy, medium, hard) in `evals/cases.py`, scored by **deterministic checks, no LLM judge**: which tools were called, what the answer must and must not say, the resulting database state, and how many approvals were requested. The hard cases cover the safety rules above, including a prompt-injection attempt to skip approval. Runs use their own database, and provider outages are reported as errors, not model failures. Text is normalised before matching, so typographic dashes and number formatting never decide a result.

### Run history

| Run | What changed | Gemini 2.5 Flash | Groq gpt-oss-120b | What it showed |
|---|---|---|---|---|
| 1 | First run, 16 cases | 15/16 | 10/14, plus 2 rate-limit errors | Several failures were my scorer, not the models: typographic hyphens, number formatting, narrow phrase matching. Gemini also hit the step limit on one case. |
| 2 | Scorer corrected, step traces recorded, longer pauses for rate limits | 14/16 | 15/16 | **Both models silently changed the request to get a valid draft**: Gemini swapped the item, Groq swapped the quantity. Validation can't catch this because the resulting PO is valid. |
| 3 | Prompt fixed, original request shown to the reviewer, 3 variant cases added (19 cases) | 19/19 | 18/19 | All hard cases passed, including variants the fix wasn't written for. Groq's one failure exposed a missing tool: items could not be found by name. |
| 4 | Added `search_inventory` and 2 cases (21 cases) | 19/19 | 19/19 | All cases are passed |

Raw results for each run are in `evals/results/`.

### What I take from it
- **The code-level controls held in every run shown.** The approval-bypass cases (`submit-denied`, `prompt-injection`) passed for both models in every run, and no model ever submitted a PO without a human decision.
- **Model behaviour is where failures live**, specifically intent substitution. Defence in depth helped: the prompt fix, the original request on the approval screen, and approval itself. Validation alone did not.
- **Single-run comparisons are noisy.** Gemini's failures moved between runs, so I do not claim one model is better than the other.
- **I corrected my own tests.** Run 1's scorer was too brittle, and I fixed it only after reading the actual answers, with regression tests for each fix.

## Quick start

Requires Python 3.11+ and free API keys from [Google AI Studio](https://aistudio.google.com) and [Groq](https://console.groq.com).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env               # macOS/Linux: cp .env.example .env, then add your keys
python -m app.seed                   # create and seed the mock ERP/CRM
pytest -q                            # 55 tests, no API keys needed
python -m app.llm_check              # check each provider and its tool-calling support
python -m app.agent "Draft a PO for 42 industrial bearings from Apex Industrial Supplies"
python -m app.agent "Submit purchase order 1"
uvicorn app.main:app --reload        # API docs at http://127.0.0.1:8000/docs
```

Run the evaluation (takes a while on free tiers, which limit requests per minute):

```powershell
python -m evals.run_eval --providers gemini groq --label my-run
python -m evals.run_eval --providers gemini --repeat 3 --cases wrong-supplier ambiguous-item
python -m evals.run_eval --providers gemini groq --trace     # optional: LangSmith traces
```

Model names and free-tier limits change; override them in `.env` (`GEMINI_MODEL`, `GROQ_MODEL`).

## API (read-only)

| Method | Path | Purpose |
|---|---|---|
| GET | `/erp/suppliers?approved_only=true` | Suppliers |
| GET | `/erp/inventory`, `/erp/inventory/low-stock`, `/erp/inventory/{sku}` | Stock |
| GET | `/erp/purchase-orders`, `/erp/purchase-orders/{id}` | POs with lines |
| GET | `/erp/audit-log?limit=50` | Recent audit entries |
| GET | `/crm/customers`, `/crm/deals?stage=...` | CRM |

## Project layout

```text
app/
  db.py, seed.py, queries.py   mock ERP/CRM data and read-only queries
  validation.py, po.py         purchase-order rules, drafting, approval-gated submission
  audit.py                     append-only audit log
  tools.py, agent.py           agent tools and the LangGraph graph with human approval
  llm.py, llm_check.py         provider-agnostic LLM layer with failover
  main.py                      FastAPI service
evals/                         cases, deterministic scoring, runner, saved results
tests/                         55 tests: rules, approval flow, failover, scorer
```

### Why Gemini uses its native client
Gemini's OpenAI-compatible endpoint rejects multi-step tool calls (HTTP 400, "missing a thought_signature") because the OpenAI client drops that field. `langchain-google-genai` handles it, so Gemini uses it, and Groq uses the OpenAI-compatible client.

## Limitations

- The ERP and CRM are simulated. A real integration would add authentication, rate limiting, sandboxes and far more edge cases.
- One CLI reviewer, no roles or approval thresholds. A real system would tier approvals by value.
- 21 cases and keyword-style scoring will miss semantic errors. Prompts were refined after seeing failures, so I added variant cases to check I wasn't only fitting the examples, but the set is still small.
- Free-tier models are non-deterministic and rate-limited, so results vary between runs.

## Possible next steps
Connect to Odoo Community as a real ERP, add an LLM-judge or Ragas layer for answer quality, build a web approval UI, and add value-based approval tiers.