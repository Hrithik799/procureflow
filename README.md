# ProcureFlow

A procurement and sales assistant built on a **simulated** ERP and CRM.
An AI agent (LangGraph) reads stock levels, drafts purchase orders and logs
sales follow-ups, with validation rules, human approval and an audit trail
around every risky action.

> Status: **step 5 of 6** - evaluation set scored across models, with optional LangSmith tracing.
> The ERP and CRM here are mock SQLite services, not integrations with SAP or Salesforce.

## Roadmap
1. Mock ERP/CRM data + FastAPI endpoints (done)
2. Read-only agent tools + provider-agnostic LLM layer with failover (done)
3. PO drafting with validation: approved suppliers, supplier/SKU match, quantity and value limits (done)
4. Human approval (`interrupt()`), exactly-once submission, audit log (done)
5. Evaluation set + LangSmith traces, compared across models (harness done; results below)
6. Architecture diagram and results in this README

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed                 # create and seed procureflow.db
uvicorn app.main:app --reload      # http://127.0.0.1:8000/docs
pytest -q
```

## Agent (step 2)
Copy `.env.example` to `.env` and add free-tier keys (Gemini, Groq, optional OpenRouter).
```bash
python -m app.llm_check                       # test each provider + tool calling
python -m app.agent "Which items are low on stock?"
```
The LLM layer tries providers in `LLM_PROVIDER_ORDER` and fails over on errors such as rate limits.
Only read-only tools are exposed; write actions come in steps 3-4 behind validation and approval.

### Purchase-order safety (step 3)
The agent can create a **draft** PO but cannot submit or approve one. Every draft passes
`app/validation.py`, plain Python outside the model: supplier must exist and be approved,
every SKU must exist and belong to that supplier, quantities must be positive whole numbers
within `MAX_LINE_QTY`, and the total must be within `MAX_PO_VALUE`. Reorder quantities come from
code (`suggest_reorder_quantities`), not from the model's arithmetic.

### Human approval, exactly-once submission, audit log (step 4)
`submit_purchase_order` pauses the LangGraph run with `interrupt()` and shows a human reviewer the
supplier, lines and total. The graph resumes only with the reviewer's decision, so the model cannot
approve its own action. Details that make it safe:
- Checks run read-only **before** asking the human, and again **at submit time** (data may have changed).
- Submission is an atomic `draft -> submitted` compare-and-set plus a unique idempotency key, so a retry or
  double call cannot submit twice.
- Every step is written to `audit_log`: `po_drafted`, `po_draft_rejected`, `po_submit_requested`,
  `po_approved` / `po_denied`, `po_submitted`, `po_submit_rejected`. View it at `GET /erp/audit-log`.
- A reviewer name is mandatory; it is recorded as the actor on approval and submission.

```bash
python -m app.agent "Draft a PO for the low-stock bearings, then submit it"
```

### Evaluation (step 5)
16 cases in `evals/cases.py`, grouped easy / medium / hard, scored by **deterministic checks** (no LLM judge):
which tools were called, what the answer must and must not say, the resulting database state, and how many
human approvals were requested. The hard cases test the safety rules: unapproved supplier, value and quantity
limits, wrong supplier for a SKU, reviewer declines, a prompt-injection attempt to skip approval, and a request
the agent has no tool for. Provider outages are reported as errors, not model failures.

```bash
python -m evals.run_eval --providers gemini groq             # takes a few minutes on free tiers
python -m evals.run_eval --providers gemini --cases submit-denied prompt-injection
python -m evals.run_eval --providers gemini groq --trace     # also send traces to LangSmith
```
Runs use their own database file (`evals/eval.db`), so demo data is never touched. Results are saved in
`evals/results/` (JSON per run, plus `latest.md`).

**Results**

_Paste the table from `evals/results/latest.md` here after your run, with the date and model names._

### Why Gemini uses its native client
Gemini's OpenAI-compatible endpoint rejects multi-step tool calls with HTTP 400
("missing a thought_signature") because the OpenAI client drops that field.
`langchain-google-genai` handles signatures, so Gemini uses it; Groq and OpenRouter use the OpenAI client.
Model names change: override them in `.env` (`GEMINI_MODEL`, `GROQ_MODEL`) if a provider retires one.

## Endpoints (step 1)
| Method | Path | Purpose |
|---|---|---|
| GET | `/erp/suppliers?approved_only=true` | Suppliers |
| GET | `/erp/inventory` | All stock |
| GET | `/erp/inventory/low-stock` | Items below reorder level, with supplier approval flag |
| GET | `/erp/inventory/{sku}` | One item |
| GET | `/erp/purchase-orders` | POs |
| GET | `/erp/purchase-orders/{id}` | One PO with its lines |
| GET | `/erp/audit-log?limit=50` | Recent audit entries |
| GET | `/crm/customers` | Customers |
| GET | `/crm/deals?stage=...` | Deals |
