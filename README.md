# ProcureFlow

A procurement and sales assistant built on a **simulated** ERP and CRM.
An AI agent (LangGraph) reads stock levels, drafts purchase orders and logs
sales follow-ups, with validation rules, human approval and an audit trail
around every risky action.

> Status: **step 3 of 6** - agent drafts purchase orders behind deterministic validation.
> The ERP and CRM here are mock SQLite services, not integrations with SAP or Salesforce.

## Roadmap
1. Mock ERP/CRM data + FastAPI endpoints (done)
2. Read-only agent tools + provider-agnostic LLM layer with failover (done)
3. PO drafting with validation: approved suppliers, supplier/SKU match, quantity and value limits (done)
4. Human approval (`interrupt()`), idempotency keys, audit log
5. Evaluation set + LangSmith traces, compared across models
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
| GET | `/crm/customers` | Customers |
| GET | `/crm/deals?stage=...` | Deals |
