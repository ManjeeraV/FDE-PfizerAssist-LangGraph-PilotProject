# Pfizer Assist: Architecture

Pfizer Assist is a read-only LangGraph workflow, served by FastAPI and deployed on Vercel. It answers two kinds of
questions:

- **Claims validation** (Finance): approve, reject or escalate an expiry/near-expiry claim, check a claim's status, and
  validate a claim amount.
- **Stock and expiry risk** (Supply Chain and Demand Planning): batches below 60% shelf life, stock under 60 days to
  expiry, FEFO breaches, dispatch batch plans, allocation excess, and stockout or low-cover flags.

The model used is **gpt-4o-mini**. The model only extracts fields, chooses which lookup to run next, and explains
results. Plain Python in `agent/rules.py` makes every decision and computes every number. Those rules come from
CO-POL-014 (Trade & Returns Policy), SC-AGR-CF-003 (C&F Agreement & SOP), the Q1 FY27 QBR Finance Pack and the Company
Overview.

---

## 1. Workflow graph (as built in `agent/graph.py`)

```mermaid
flowchart TD
    START([START]) --> N1["1 input_message<br/><i>plain code</i>"]
    N1 --> N2["2 gate<br/>validate_and_classify_query<br/><i>plain code</i>"]
    N2 -. "3 query_router: claim" .-> C41
    N2 -. "3 query_router: stock" .-> S51
    N2 -. "3 query_router: reject" .-> REJ["reject<br/><i>plain code</i>"]

    subgraph CLAIM["Claim branch (Finance)"]
        C41["4.1 extract_claim<br/><i>gpt-4o-mini, structured output</i>"] --> C42["4.2 investigate_claim<br/><i>gpt-4o-mini + bound tools</i>"]
        C42 -. "4.4 clm_investigate_router: tool_calls" .-> C43[["4.3 claim_tools<br/><i>ToolNode</i>"]]
        C43 -- "results (loop back)" --> C42
        C42 -. "no tool_calls" .-> C45{"4.5 policy_check_claim<br/><i>rules.py decides, LLM explains</i>"}
        C42 -. "max trips" .-> C47["4.7 escalate_claim"]
        C45 -. "APPROVE / REJECT / STATUS" .-> C46["4.6 respond_claim"]
        C45 -. "ESCALATE" .-> C47
    end

    subgraph STOCK["Stock branch (Supply Chain)"]
        S51["5.1 extract_stock_risk<br/><i>gpt-4o-mini, structured output</i>"] --> S52["5.2 investigate_stock<br/><i>gpt-4o-mini + bound tools</i>"]
        S52 -. "5.4 stk_investigate_router: tool_calls" .-> S53[["5.3 stock_tools<br/><i>ToolNode</i>"]]
        S53 -- "results (loop back)" --> S52
        S52 -. "no tool_calls" .-> S55{"5.5 policy_check_stock<br/><i>rules.py decides, LLM explains</i>"}
        S52 -. "max trips" .-> S57["5.7 escalate_stock"]
        S55 -. "LOW / MEDIUM / not found" .-> S56["5.6 respond_stock"]
        S55 -. "HIGH or FEFO breach" .-> S57
    end

    REJ --> END([END])
    C46 --> END
    C47 --> END
    S56 --> END
    S57 --> END
```

Legend: solid arrow = fixed edge; dotted arrow = conditional edge; `[[ ]]` = ToolNode; `{ }` = policy decision
node. The trip cap is `MAX_TRIPS` (default 4).

| Edge type | From → To | Decided by |
|---|---|---|
| Conditional | gate → extract_claim / extract_stock_risk / reject | `query_router` (query_type) |
| Conditional | investigate_claim → claim_tools / policy_check_claim / escalate_claim | `clm_investigate_router` |
| Loop | claim_tools → investigate_claim | fixed |
| Conditional | policy_check_claim → respond_claim / escalate_claim | `route_after_claim_policy` |
| Conditional | investigate_stock → stock_tools / policy_check_stock / escalate_stock | `stk_investigate_router` |
| Loop | stock_tools → investigate_stock | fixed |
| Conditional | policy_check_stock → respond_stock / escalate_stock | `route_after_stock_policy` |

---

## 2. Python files

### Application root
| File | Description |
|---|---|
| `app.py` | FastAPI entrypoint and the Vercel function. `GET /api/health` reports the model and whether a key is set. `POST /api/ask` runs one question through the graph. Serves `public/` when run locally. |

### `agent/`: core
| File | Description |
|---|---|
| `agent/__init__.py` | Package marker. |
| `agent/state.py` | `GraphState`, the shared state passed between nodes (question, query type, messages, extracted fields, facts, evidence, trip counters, claim status, stock risk, reason codes, next action, escalation, trace). Also defines the Pydantic schemas `ClaimFields` and `StockQuery` that the model fills. |
| `agent/llm.py` | The only module that knows the model provider. Returns gpt-4o-mini through OpenAI (`OPENAI_API_KEY`), or through OpenRouter (`OPENROUTER_API_KEY`) as a fallback. |
| `agent/data.py` | Cached, read-only CSV loaders and lookup indexes for batches, SKUs, stockists, primary sales, claims and the C&F stock snapshot. Also resolves CFA codes and cities, and sets the reference date (`AS_OF`). |
| `agent/policy.py` | Policy constants with their clause references: claim windows, 60% RSL rule, 60-day block, 2-month top-up and so on. Also holds the named owners for escalation and the policy text given to the explanation prompts. |
| `agent/rules.py` | Deterministic business rules. **Claims:** window, batch/SKU/expiry match, invoice evidence, quantity cap including free packs and earlier claims, PTS valuation, duplicate check, credit-note turnaround, and `evaluate_claim`. **Stock:** FEFO at-risk projection, RSL below 60%, under 60 days to expiry, cover flags, FEFO violations, dispatch plan, allocation share and excess, and `evaluate_stock`. |
| `agent/graph.py` | Builds and compiles the LangGraph `StateGraph`: nodes, conditional edges and tool loops. `run_question()` turns the final state into the API response. |

### `agent/nodes/`: one file per graph node
| File | Node | Type | Description |
|---|---|---|---|
| `common.py` | n/a | helpers | `MAX_TRIPS`, `run_tool_calls()` (runs tools and records evidence), and `explain()` (the model writes the explanation; falls back to plain text). |
| `input_message.py` | 1 | plain | Normalises the question and initialises the state. |
| `gate.py` | 2 | plain | `validate_and_classify_query`: checks length, blocks write, login, injection and patient-data requests, and scores keywords to classify the question as claim, stock or reject. |
| `query_router.py` | 3 | conditional | Routes to `extract_claim`, `extract_stock_risk` or `reject`. |
| `reject.py` | n/a | plain | Polite refusal that lists what is in scope. |
| `extract_claim.py` | 4.1 | model | Structured extraction of claim no., stockist, CFA, SKU, batch, qty, dates, invoice, value, type and intent. Also handles pasted stockist emails. |
| `investigate_claim.py` | 4.2 | model + tools | gpt-4o-mini bound to the claim tools chooses the next lookup and counts trips. |
| `claim_tools_node.py` | 4.3 | ToolNode | Runs the claim tool calls; results loop back to 4.2. |
| `clm_investigate_router.py` | 4.4 | conditional | Goes to tools if the model asked for some, to escalate if the trip cap is hit, otherwise to the policy check. |
| `policy_check_claim.py` | 4.5 | rules + model | `rules.evaluate_claim` sets the claim status (APPROVE, REJECT, ESCALATE or STATUS) and the reason; the model explains it. |
| `respond_claim.py` | 4.6 | plain | Formats the status, value at PTS, checks with clause references, and the next action. |
| `escalate_claim.py` | 4.7 | plain | Hands the claim to a named owner (Neha Bansal, the Area Manager or the C&F verifier) with the reason. |
| `extract_stock_risk.py` | 5.1 | model | Structured extraction of CFA or city, SKU, batch, invoice and stockist, and the intent (one of 6). |
| `investigate_stock.py` | 5.2 | model + tools | gpt-4o-mini bound to the stock tools chooses lookups and counts trips. |
| `stock_tools_node.py` | 5.3 | ToolNode | Runs the stock tool calls; results loop back to 5.2. |
| `stk_investigate_router.py` | 5.4 | conditional | Goes to tools, escalate at the trip cap, or the policy check. |
| `policy_check_stock.py` | 5.5 | rules + model | Computes findings for the intent; `rules.evaluate_stock` sets the risk (LOW, MEDIUM, HIGH or UNKNOWN), value at PTS and reason codes; the model explains. |
| `respond_stock.py` | 5.6 | plain | Formats the risk, value, reason codes, explanation and next action. |
| `escalate_stock.py` | 5.7 | plain | Hands HIGH-risk results or FEFO breaches to a named owner (Kavita Rao, Vaishali Kapoor, or Subhajit Banerjee for the East). |

### `agent/tools/`
| File | Description |
|---|---|
| `tools/__init__.py` | Exports `CLAIM_TOOLS` and `STOCK_TOOLS`. |
| `tools/claim_tools.py` | Read-only claim lookups bound to node 4.2 (see section 3). |
| `tools/stock_tools.py` | Read-only stock lookups bound to node 5.2 (see section 3). |

### `tests/` (pytest, no API key needed)
| File | Description |
|---|---|
| `test_rules.py` | One test per business rule: windows, quantity cap, valuation, cover flags, at-risk projection, dispatch plan, FEFO, allocation. |
| `test_gate.py` | Gate classification for claim, stock and reject, including write and injection requests. |
| `test_tools.py` | Tool lookups, and confirms that unknown codes return not-found rather than invented values. |
| `test_graph.py` | End-to-end graph and API runs with a fake LLM: claim branch, escalation, trip cap, stock branch, not-found, reject. |

---

## 3. Tool functions

### `agent/tools/claim_tools.py` (node 4.3)
| Function | What it retrieves | Source |
|---|---|---|
| `lookup_claim(claim_no)` | One claim from the register: stockist, CFA, SKU, batch, claimed expiry, qty, value, type, invoice ref, status, verifier, credit note, remarks, and the credit-note turnaround against the 30-day target. | `expiry_claims.csv` |
| `lookup_invoice_lines(invoice_no \| stockist_code + batch_no)` | Primary-sales lines for an invoice, or every line of a batch billed to a stockist, with total invoiced and free packs. | `primary_sales.csv` |
| `lookup_batch(batch_no)` | Batch master record joined to the SKU: product, mfg site and date, expiry date, PTS/MRP. | `batch_master.csv`, `sku_master.csv` |
| `lookup_sku(sku_code \| product_text)` | SKU details by code, or matching SKUs by product words (e.g. "Amox-Clav 625"). | `sku_master.csv` |
| `find_duplicate_claims(stockist_code, batch_no)` | Earlier non-rejected claims on the same stockist and batch: count, total qty, status, credit notes. | `expiry_claims.csv` |
| `batch_record(batch_no)` | Plain helper behind `lookup_batch`, used by tests. | `batch_master.csv` |

### `agent/tools/stock_tools.py` (node 5.3)
| Function | What it retrieves | Source |
|---|---|---|
| `get_batch_expiry(batch_no \| cnf_code/city, max_rsl_pct, max_days)` | Expiry, days left, RSL %, projected at-risk packs and exposure at PTS for one batch, or for all batches below 60% RSL or under N days to expiry at a CFA. | `cnf_stock_snapshot.csv`, `batch_master.csv` |
| `get_cnf_stock(cnf_code/city, sku_code)` | Stock position by CFA and SKU: on hand, cover months, STOCKOUT/LOW/HIGH flag, at-risk packs, exposure. | `cnf_stock_snapshot.csv` |
| `get_outward_rate(cnf_code, sku_code)` | Rolling 3-month average monthly outward packs for a SKU at a CFA. | `cnf_stock_snapshot.csv` |
| `get_sales_history(cnf_code, sku_code, stockist_code, months)` | Monthly primary-sales packs (invoiced + free) for the last N months, with optional filters. | `primary_sales.csv` |
| `get_allocation_share(cnf_code, sku_code)` | The CFA's derived share of national primary sales, allocated monthly volume, the 2-month ceiling, excess packs and value, and CFAs that are short on the same SKU. | `primary_sales.csv`, `cnf_stock_snapshot.csv` |
| `get_dispatch_order(invoice_no, sku_code, cnf_code)` | FEFO dispatch plan for an order: eligible batches (≥60 days and ≥60% RSL) in expiry order, excluded batches, short qty. | `primary_sales.csv`, `cnf_stock_snapshot.csv` |
| `get_fefo_batches(cnf_code/city, sku_code)` | Shipments in the last month that broke FEFO: picked batch vs the earlier-expiry batch on hand, with invoice and pack counts. | `primary_sales.csv`, `cnf_stock_snapshot.csv` |
| `get_sku_master(sku_code)` | SKU description, pack, shelf life, PTS, MRP; lists all SKUs if no code is given. | `sku_master.csv` |

---

## 4. Request flow and responsibilities

1. `POST /api/ask` calls `run_question()` in `graph.py`, which invokes the graph.
2. **Plain code**: the gate and routers, all rules, the respond and escalate nodes, and every exact fact (batch, date, quantity, price).
3. **Model (gpt-4o-mini)**: field extraction (4.1, 5.1), choosing the next lookup (4.2, 5.2), and plain-language explanation (4.5, 5.5).
4. The response contains: answer, status or risk, INR value at PTS, reason codes, policy checks, records, next action,
   escalation owner, tool evidence and node trace.

**Out of scope:** model training, retrieval, vector stores and embeddings, fine-tuning, multi-agent frameworks, MCP,
and writes to any client system.
