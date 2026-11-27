# Pfizer Assist: LangGraph claims and stock-risk workflow

This implements the "Pfizer Assist Workflow" in `image-3.png`. gpt-4o-mini handles the model steps. Business rules are plain Python taken from
CO-POL-014 (Trade & Returns Policy), SC-AGR-CF-003 (C&F Agreement & SOP), the Q1 FY27 QBR Finance Pack and the
Company Overview. The workflow is read-only. It does no retrieval and has no embeddings.

```
app.py                         FastAPI (/api/health, /api/ask); Vercel entrypoint
vercel.json / .vercelignore    60s function, bundles data/**
agent/state.py                 GraphState + ClaimFields / StockQuery schemas
agent/llm.py                   gpt-4o-mini (OPENAI_API_KEY, or OPENROUTER_API_KEY fallback)
agent/data.py                  CSV loaders and indexes (exact facts)
agent/policy.py                policy constants with clause refs, owners, policy text
agent/rules.py                 deterministic claim + stock rules (tested)
agent/tools/claim_tools.py     4.3 lookup_claim, lookup_invoice_lines, lookup_batch, lookup_sku, find_duplicate_claims
agent/tools/stock_tools.py     5.3 get_batch_expiry, get_cnf_stock, get_outward_rate, get_sales_history,
                                   get_allocation_share, get_dispatch_order, get_fefo_batches, get_sku_master
agent/nodes/                   one file per node:
  input_message (1) gate (2) query_router (3) reject
  extract_claim (4.1) investigate_claim (4.2) claim_tools_node (4.3) clm_investigate_router (4.4)
  policy_check_claim (4.5) respond_claim (4.6) escalate_claim (4.7)
  extract_stock_risk (5.1) investigate_stock (5.2) stock_tools_node (5.3) stk_investigate_router (5.4)
  policy_check_stock (5.5) respond_stock (5.6) escalate_stock (5.7)
agent/graph.py                 wiring, conditional edges, tool loops (MAX_TRIPS), run_question()
public/                        plain HTML/CSS/JS UI with sample questions
tests/                         pytest, no API key needed (fake LLM)
```

Who decides what: the model extracts fields (4.1/5.1), chooses lookups (4.2/5.2) and explains the outcome (4.5/5.5).
`rules.py` alone decides APPROVE/REJECT/ESCALATE, risk band and INR values. If a tool loop reaches MAX_TRIPS, the case is escalated to a
named owner.

Assumptions: "today" is the latest snapshot date, 2026-09-30 (override with `AS_OF`). The data pack has no planning
workbook, so allocation share is derived from the last 3 months of primary sales. The HIGH-risk banding threshold (INR 1 lakh) is a
pilot setting in `agent/policy.py`.

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt uvicorn pytest httpx
cp .env.example .env        # set OPENAI_API_KEY
pytest -q
uvicorn app:app --reload    # http://127.0.0.1:8000
```

## Deploy to Vercel
1. Push this folder to GitHub (`.env` is git-ignored) and import it in Vercel. Set the Root Directory to `pfizer-assist` if
   the repo root is one level up. The framework preset is FastAPI/Other.
2. Under Settings > Environment Variables, add `OPENROUTER_API_KEY` (optionally `MAX_TRIPS`, `AS_OF`).
3. Deploy, then open `/api/health` (it should show `model_key_set: true`) and try the sample chips on `/`.
Or from the CLI: `npm i -g vercel && vercel --prod` inside `pfizer-assist/`.
