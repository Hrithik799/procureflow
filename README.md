# ProcureFlow

A procurement and sales assistant built on a **simulated** ERP and CRM.
An AI agent (LangGraph) reads stock levels, drafts purchase orders and logs
sales follow-ups, with validation rules, human approval and an audit trail
around every risky action.

> Status: **step 1 of 6** - simulated ERP/CRM data and read-only API.
> The ERP and CRM here are mock SQLite services, not integrations with SAP or Salesforce.

## Roadmap
1. Mock ERP/CRM data + FastAPI endpoints (done)
2. Read-only agent tools + provider-agnostic LLM layer (free models, failover)
3. PO drafting with validation (approved suppliers, max PO value)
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
