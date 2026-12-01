# Pfizer Assist: Architecture

Pfizer Assist is a read-only LangGraph workflow, served by FastAPI and deployed on Vercel. It answers two kinds of
questions:

- **Claims validation** (Finance): approve, reject or escalate an expiry/near-expiry claim, check a claim's status,
  validate a claim amount, and validate stockist emails from the claims mailbox (`EML-…`), including emails that list
  several batches (each line is checked on its own).
- **Stock and expiry risk** (Supply Chain and Demand Planning): batches below 60% shelf life, stock under 60 days to
  expiry, FEFO breaches, dispatch batch plans, allocation excess, and stockout or low-cover flags.
- **Information lookups**: plain questions about a batch or SKU ("what is the expiry date of batch X", "tell me about
  SKU PFL1201") are answered with the facts only, marked INFO, with no risk band or value.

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
    N2 -. "3 query_router: claim (or EML- email)" .-> C41
    N2 -. "3 query_router: stock" .-> S51
    N2 -. "3 query_router: reject" .-> REJ["reject<br/><i>plain code</i>"]

    subgraph CLAIM["Claim branch (Finance)"]
        C41["4.1 extract_claim<br/><i>gpt-4o-mini, structured output</i>"] --> C42["4.2 investigate_claim<br/><i>gpt-4o-mini + bound tools</i>"]
        C42 -. "4.4 clm_investigate_router: tool_calls" .-> C43[["4.3 claim_tools<br/><i>ToolNode</i>"]]
        C43 -- "results (loop back)" --> C42
        C42 -. "no tool_calls" .-> C45{"4.5 policy_check_claim<br/><i>rules.py decides, LLM explains</i>"}
        C42 -. "max trips" .-> C47["4.7 escalate_claim"]
        C45 -. "APPROVE / REJECT / PARTIAL / STATUS / NEED_INFO" .-> C46["4.6 respond_claim"]
        C45 -. "ESCALATE" .-> C47
    end

    subgraph STOCK["Stock branch (Supply Chain)"]
        S51["5.1 extract_stock_risk<br/><i>gpt-4o-mini, structured output</i>"] --> S52["5.2 investigate_stock<br/><i>gpt-4o-mini + bound tools</i>"]
        S52 -. "5.4 stk_investigate_router: tool_calls" .-> S53[["5.3 stock_tools<br/><i>ToolNode</i>"]]
        S53 -- "results (loop back)" --> S52
        S52 -. "no tool_calls" .-> S55{"5.5 policy_check_stock<br/><i>rules.py decides, LLM explains</i>"}
        S52 -. "max trips" .-> S57["5.7 escalate_stock"]
        S55 -. "LOW / MEDIUM / INFO / not found" .-> S56["5.6 respond_stock"]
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
| `app.py` | FastAPI entrypoint and the Vercel function. `GET /api/health` reports the model, whether a key is set, and the data date (`as_of`); the UI header reads it. `POST /api/ask` runs one question through the graph. `GET /api/stats` returns the dashboard widget numbers and `GET /api/stats/records?key=…` the records behind one widget (404 for an unknown key); both are read-only and do not use the model. Serves `public/` when run locally. |

### `agent/`: core
| File | Description |
|---|---|
| `agent/__init__.py` | Package marker. |
| `agent/state.py` | `GraphState`, the shared state passed between nodes (question, query type, messages, extracted fields, `claim_email` (the cited mailbox email), `claim_lines` (one entry per claim line), facts, evidence, trip counters, claim status, stock risk, reason codes, next action, escalation, trace). Also defines the Pydantic schemas the model fills: `ClaimFields` (with a `lines` list of `ClaimLine` for multi-line claims) and `StockQuery` (7 intents, including `fact_lookup`). |
| `agent/llm.py` | The only module that knows the model provider. Returns gpt-4o-mini through OpenAI (`OPENAI_API_KEY`), or through OpenRouter (`OPENROUTER_API_KEY`) as a fallback. |
| `agent/data.py` | Cached, read-only CSV loaders and lookup indexes for batches, SKUs, stockists, primary sales, claims, claim emails (`emails_by_id`, `email_ids`) and the C&F stock snapshot. A blank claim value stays blank (not 0). Also resolves CFA codes and cities, and sets the reference date (`AS_OF`). |
| `agent/policy.py` | Policy constants with their clause references: claim windows, 60% RSL rule, 60-day block, 2-month top-up and so on. Also holds the named owners for escalation and the policy text given to the explanation prompts. |
| `agent/rules.py` | Deterministic business rules. **Claims:** window, batch and expiry check, invoice evidence, quantity cap including free packs and earlier claims, PTS valuation, duplicate check, credit-note turnaround, `evaluate_claim` (one claim) and `evaluate_claims` (several lines). Helpers fill gaps from the data: `stockist_from_invoice`, `batch_from_invoice`, `sku_label`. **Stock:** FEFO at-risk projection, RSL below 60%, under 60 days to expiry, cover flags (incl. `NOT_STOCKED`) and cover gap, FEFO violations, dispatch plan, allocation share and excess, `stock_facts` / `describe_stock_facts` for INFO answers, and `evaluate_stock`. See section 5 for the rules added after the first build. |
| `agent/graph.py` | Builds and compiles the LangGraph `StateGraph`: nodes, conditional edges and tool loops. `run_question()` turns the final state into the API response. |

### `agent/nodes/`: one file per graph node
| File | Node | Type | Description |
|---|---|---|---|
| `common.py` | n/a | helpers | `MAX_TRIPS`, `run_tool_calls()` (runs tools and records evidence), and `explain()` (the model writes the explanation; falls back to plain text). |
| `input_message.py` | 1 | plain | Normalises the question and initialises the state. |
| `gate.py` | 2 | plain | An `EML-` reference that exists in `claim_emails.csv` always goes to the claim branch (an unknown `EML-` id is rejected). Otherwise `validate_and_classify_query` checks length, blocks write, login, injection and patient-data requests, and scores keywords to classify the question as claim, stock or reject (a tie goes to claim). Claim words include `claim` and `return` as substrings, plus exp/expire/expiring/expiry; stock words include a SKU code (`PFL####`) and the word "SKU". |
| `query_router.py` | 3 | conditional | Routes to `extract_claim`, `extract_stock_risk` or `reject`. |
| `reject.py` | n/a | plain | Polite refusal that lists what is in scope. |
| `extract_claim.py` | 4.1 | model | Structured extraction of claim no., stockist, CFA, SKU, product, batch, qty, dates, invoice, value, type, intent, and `lines` for multi-line claims. For an `EML-` email the model reads the email's sender, mailbox stockist, subject and body. Code guards after the model: `claim_no` is kept only if it looks like `CLM-yyyy-n…`; product shorthand ("Amlo 5") is moved out of `sku_code` into `product`; the mailbox stockist overrides the model; the email's received date fills a missing claim date; header fields are copied onto every line. The prompt says a purchase date ("we got in April 2024") is not an expiry date. |
| `investigate_claim.py` | 4.2 | model + tools | gpt-4o-mini bound to the claim tools chooses the next lookup and counts trips. Multi-line claims pass every line to the model. |
| `claim_tools_node.py` | 4.3 | ToolNode | Runs the claim tool calls; results loop back to 4.2. |
| `clm_investigate_router.py` | 4.4 | conditional | Goes to tools if the model asked for some, to escalate if the trip cap is hit, otherwise to the policy check. |
| `policy_check_claim.py` | 4.5 | rules + model | `rules.evaluate_claim` (or `evaluate_claims` for several lines) sets the status: APPROVE, REJECT, ESCALATE, STATUS, NEED_INFO or PARTIAL (some lines approved, some rejected). The model explains it; NEED_INFO is written in plain code, with no model call. |
| `respond_claim.py` | 4.6 | plain | Formats the status, value at PTS (approved vs claimed for multi-line), a line-by-line summary, checks with clause references, and the next action. |
| `escalate_claim.py` | 4.7 | plain | Hands the claim to a named owner (Neha Bansal or the Area Manager) with the reason, and lists which lines need the owner for multi-line claims. |
| `extract_stock_risk.py` | 5.1 | model | Structured extraction of CFA or city, SKU, batch, invoice and stockist, and the intent (one of 7: the six risk checks plus `fact_lookup` for plain questions about a batch or SKU, including a bare code such as "SKU PFL1002"). |
| `investigate_stock.py` | 5.2 | model + tools | gpt-4o-mini bound to the stock tools chooses lookups and counts trips. |
| `stock_tools_node.py` | 5.3 | ToolNode | Runs the stock tool calls; results loop back to 5.2. |
| `stk_investigate_router.py` | 5.4 | conditional | Goes to tools, escalate at the trip cap, or the policy check. |
| `policy_check_stock.py` | 5.5 | rules + model | Computes findings for the intent; `rules.evaluate_stock` sets the risk (LOW, MEDIUM, HIGH or UNKNOWN), value at PTS and reason codes; the model explains. For `fact_lookup` it skips the risk check and returns INFO (or NOT_FOUND) with an answer written in code from `stock_facts`, no value and no escalation. |
| `respond_stock.py` | 5.6 | plain | Formats the risk, value, reason codes, explanation and next action; for INFO, just the facts. |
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
| `test_rules.py` | One test per business rule: windows, quantity cap, valuation (incl. blank claim value), cover flags (incl. NOT_STOCKED) and cover gap, at-risk projection, dispatch plan (fully invoiced, short and valued), FEFO, allocation, NEED_INFO and missing/invalid invoice escalation, stockist/batch from invoice, expiry WARN, register claim date, multi-line claims, and INFO facts. |
| `test_gate.py` | Gate classification for claim, stock and reject, including write and injection requests; every `EML-` email routes to claim; field-style input, return/expiry words and SKU-code questions; extract_claim guards (email id never a claim no., shorthand never a SKU code, multi-line header copy). |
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
| `get_dispatch_order(invoice_no, sku_code, cnf_code)` | Dispatch plan for an order. Batches already invoiced count as the dispatch; only the outstanding qty is planned from eligible stock (≥60 days and ≥60% RSL) in expiry order. Also returns excluded batches, short qty, earlier-expiry batches that were skipped, and invoiced batches below the RSL rule. | `primary_sales.csv`, `cnf_stock_snapshot.csv`, `batch_master.csv` |
| `get_fefo_batches(cnf_code/city, sku_code)` | Shipments in the last month that broke FEFO: picked batch vs the earlier-expiry batch on hand, with invoice and pack counts. | `primary_sales.csv`, `cnf_stock_snapshot.csv` |
| `get_sku_master(sku_code)` | SKU description, pack, shelf life, PTS, MRP; lists all SKUs if no code is given. | `sku_master.csv` |

---

## 4. Request flow and responsibilities

1. `POST /api/ask` calls `run_question()` in `graph.py`, which invokes the graph.
2. **Plain code**: the gate and routers, all rules, the respond and escalate nodes, and every exact fact (batch, date, quantity, price).
3. **Model (gpt-4o-mini)**: field extraction (4.1, 5.1), choosing the next lookup (4.2, 5.2), and plain-language explanation (4.5, 5.5).
4. The response contains: answer, status or risk, INR value at PTS, reason codes, policy checks, records, next action,
   escalation owner, tool evidence and node trace.

---

## 5. Decision rules added after the first build

### Claims (`evaluate_claim`)
| Situation | Result |
|---|---|
| Valid `CLM-` number | Register fields fill gaps; the **register claim date always wins** over a typed date or an email's received date. |
| Batch number given | The batch is authoritative: its SKU comes from batch_master and product shorthand is ignored (no SKU mismatch check). |
| Claimed expiry ≠ batch expiry | **WARN** (`EXPIRY_MATCH_WARN`); validation uses the batch-master expiry. WARN does not change the status. |
| No stockist, valid invoice with one stockist | Stockist is taken from the invoice (a PASS check records this). |
| No batch, invoice given | One batch on the invoice → used; several → matched by SKU code or full description, otherwise asked for (options listed with SKU descriptions). |
| Invoice missing or not in primary sales | **ESCALATE** to the Area Manager (`INVOICE_MISSING` / `INVOICE_INVALID`, CO-POL-014 §5.4); other missing inputs are listed in the same message. |
| Valid invoice but stockist, batch, qty or claim date missing | **NEED_INFO**: one message lists everything missing; the claim date is never defaulted. |
| Blank claim value in the register | Treated as not stated (value reported, not compared). |
| Several lines in one claim | Each line evaluated separately; overall ESCALATE > NEED_INFO > APPROVE / REJECT (all agree) > PARTIAL. Value = approved lines at PTS. |
| STATUS answer with no credit note | Shows "not issued yet" instead of null. |

### Stock (`evaluate_stock`)
| Intent | Value at PTS | Risk notes |
|---|---|---|
| `shelf_life_lt_60pct`, `expiry_lt_60d` | Projected expiry exposure (stock that cannot sell before the 60-day block) | HIGH if any batch is under 60 days or exposure ≥ INR 1 lakh |
| `stock_position` | Cover gap (packs to reach 1 month of cover × PTS) + expiry exposure, reported separately | `SALES_AT_RISK_COVER_GAP`; `NOT_STOCKED` (no stock and no outward) is not a stockout |
| `dispatch_batches` | Short packs × PTS (lost sale, SOP 2.4) | `SHORT_SUPPLY` only for qty not invoiced and not available; `INVOICED_BATCH_DIFFERS_FROM_FEFO` only if an eligible earlier-expiry batch was skipped |
| `allocation_excess` | Excess over the 2-month ceiling × PTS | HIGH on any excess |
| `fact_lookup` | none | INFO / NOT_FOUND, no escalation |

---

## 6. Front end (`public/`)

| File | What it does |
|---|---|
| `index.html` | Header bar (PA badge, title, Read-only / data date / model pills), query box, then the dashboard widgets (Batch expiry and Claims panels, each with a minimize button, plus a records panel opened by a click), then the tip line and three sample cards (Finance · claims 1–5, Supply chain · stock 6–11, Info · lookup 12–13), then the output panels. Asset links carry a `?v=` version to avoid stale browser caches. |
| `app.js` | Clicking a sample only loads it into the box; **Ask** runs it. Renders the answer with a small safe Markdown formatter (`md()`), the trace as a timeline (`traceStep()`), and tool evidence as cards (`evidenceCard()`). Fills the header pills from `/api/health`. Loads the widgets from `/api/stats` (`loadDash()`); a click or Enter on a tile or CFA bar calls `/api/stats/records` (`drill()`) and shows the records, with **Download CSV** (built in the browser) and **Close**. **Ask** closes the records panel (`closeDrill()`) so the answer is the focus. The **–/+** button (or a double-click on the header) minimizes or restores each widget panel (`setMin()`); the state is kept in the browser's localStorage. Claim and batch numbers in the records load a query into the box. All text is HTML-escaped. |
| `style.css` | Dark-blue panel headers for Answer, Next action, Policy checks, Records, Workflow trace and Tool evidence; status badges (APPROVE, REJECT, ESCALATE, PARTIAL, NEED_INFO, INFO…); result colours (PASS, WARN, GAP, FAIL); widget tiles coloured by expiry bucket, CFA bars, selected-tile outline, minimized panels (header only), and the records panel. |

**Out of scope:** model training, retrieval, vector stores and embeddings, fine-tuning, multi-agent frameworks, MCP,
and writes to any client system.

---

## 7. Dashboard widgets

Read-only headline numbers shown between the query box and the sample cards. Each panel can be minimized to its header (remembered per browser); clicking **Ask** closes any open records panel. They are computed in plain Python from `data/` by
`rules.dashboard_stats()` and `rules.dashboard_records(key)`; no model call, no write-back. "Today" is `AS_OF`
(latest snapshot, 2026-09-30).

### Batch expiry (all batches in `batch_master.csv`)
| Tile | Rule | Sub-line |
|---|---|---|
| Expired | days to expiry < 0 | batches still on hand at a C&F |
| 0–30 days | 0–30 days | "blocked" (under 60 days, CO-POL-014 §7.1) · with stock |
| 30–60 days | 31–60 days | "blocked" · with stock |
| 60–90 days | 61–90 days | with stock |
| 90 days – 1 year | 91–365 days | with stock · value at PTS |

Buckets do not overlap: each batch is counted once. "With stock" = packs on hand at any C&F in the latest snapshot.

### Claims (`expiry_claims.csv`, status = Pending)
| Widget | Rule |
|---|---|
| Pending claims | count of Pending claims; sub-line = open longer than the 30-day settlement target (§5.6) |
| Pending amount | sum of claim value, or qty × current PTS when the value is blank |
| Pending without invoice no. | Pending claims with no `original_invoice_ref` (need Area Manager approval, §5.4) |
| Pending by C&F agent | one bar per CFA: count and amount |

### Records behind each widget (`GET /api/stats/records?key=…`)
| Key | Records | Order |
|---|---|---|
| `batches:expired`, `batches:0-30`, `batches:30-60`, `batches:60-90`, `batches:90-365` | batch, SKU, product, mfg date, expiry, days to expiry, % shelf life left, stock at C&F (packs, INR at PTS) | batches held at a C&F first, then nearest expiry |
| `pending` | claim no., date, stockist, CFA, SKU, batch, qty, value, type, invoice ref, days open | oldest first |
| `pending_value` | same | highest value first |
| `pending_no_invoice` | same | oldest first |
| `pending_cnf:<CFA>` (e.g. `pending_cnf:CF-E01`) | same, for one CFA | oldest first |

The UI shows the first 200 rows; **Download CSV** exports all of them. `tests/test_rules.py` checks that every widget
count equals the number of records its click returns.

