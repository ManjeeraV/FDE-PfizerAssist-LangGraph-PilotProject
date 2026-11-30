# Pfizer Assist: LangGraph claims and stock-risk workflow

This implements the "Pfizer Assist Workflow" in `image-3.png`. gpt-4o-mini handles the model steps. Business rules are plain Python taken from
CO-POL-014 (Trade & Returns Policy), SC-AGR-CF-003 (C&F Agreement & SOP), the Q1 FY27 QBR Finance Pack and the
Company Overview. The workflow is read-only. It does no retrieval and has no embeddings.

```
app.py                         FastAPI (/api/health, /api/ask); Vercel entrypoint
vercel.json / .vercelignore    60s function, bundles data/**
agent/state.py                 GraphState + ClaimFields (with multi-line ClaimLine) / StockQuery (7 intents) schemas
agent/llm.py                   gpt-4o-mini (OPENAI_API_KEY, or OPENROUTER_API_KEY fallback)
agent/data.py                  CSV loaders and indexes (exact facts), incl. claims-mailbox emails (EML-...)
agent/policy.py                policy constants with clause refs, owners, policy text
agent/rules.py                 deterministic claim + stock rules (tested), INFO facts for batch/SKU lookups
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
public/                        plain HTML/CSS/JS UI: header bar, 13 sample tiles in 3 cards, answer/trace/evidence panels
tests/                         pytest, no API key needed (fake LLM)
```

Who decides what: the model extracts fields (4.1/5.1), chooses lookups (4.2/5.2) and explains the outcome (4.5/5.5).
`rules.py` alone decides the status (APPROVE / REJECT / ESCALATE / PARTIAL / NEED_INFO / STATUS), the risk band
(LOW / MEDIUM / HIGH, or INFO for plain lookups) and INR values. If a tool loop reaches MAX_TRIPS, the case is escalated to a
named owner.

Assumptions: "today" is the latest snapshot date, 2026-09-30 (override with `AS_OF`). The data pack has no planning
workbook, so allocation share is derived from the last 3 months of primary sales. The HIGH-risk banding threshold (INR 1 lakh) is a
pilot setting in `agent/policy.py`.

## What it handles
- **Claims:** review a claim (`CLM-…`), claim status, validate an amount from pasted email text, review a mailbox
  email (`Review EML-002`, multi-line emails checked line by line). Missing inputs → NEED_INFO (one message lists
  them); missing or unknown invoice → ESCALATE to the Area Manager (CO-POL-014 §5.4).
- **Stock:** <60% shelf life, <60 days to expiry, FEFO breaches, dispatch batches, allocation excess, stockouts /
  low cover (valued as the cover gap at PTS).
- **Info:** "tell me about SKU PFL1201", "what is the expiry date of batch D2500228" → facts only, INFO badge.

See `ARCHITECTURE.md` for the graph, every file, tool and decision rule.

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
3. Deploy, then open `/api/health` (it should show `model_key_set: true` and `as_of`) and try the samples on `/`
   (click a sample to load it, then press **Ask**).
Or from the CLI: `npm i -g vercel && vercel --prod` inside `pfizer-assist/`.
