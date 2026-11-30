# Instructions for the coding agent

Read this file before every task. Keep it short and keep it true.

## What we are building
<Job : Batch Level Expiry triage
User: Primary: Kavita Rao from Supply Chain; Operational users: Subhajit Banerjee and C&F managers; planning user Vaishali Kapoor
Tool: Validates batch or C&F alerts with remaining shelf life, stock cover, projected at risk, indicative PTS exposure, reason codes and suggestive next action
Job: Stock Availability context
User: Primary user: Vaishali Kapoor, Kavita Rao, Arjun Sethi and Regional Sales manager
Tool: Shows C&F SKU stockout or low-cover or high-cover indicates alongside expiry risk. Suggest the risk value in PTS
Job : Financial Claims validation
User: Primary: Neha Bansal and the two person claims team; Supporting users: C&F verifiers and area managers
Tool: Checks claims window, stockist-sku-batch match; expiry-date match, invoice or purchase ledger evidence, cummulative quantity billed(including free packs), PTS Valuation, earlier claim on the same stockist and batch, credit notes status. 
Provide claim status (approve or reject) along with the reason evidence references and recommendations for suggestive next action

>

## Architecture
<Your graph: Pfizer Assist Workflow
Plain nodes: 1. Input Message, 2.Gate, 3.Query Router , 4.4 clm_investiate_router, 5.4 stk_investigate_router, 4.6 Respond, 4.7 Esclate, 5.6 Respond, 5.7 Escalate
Model nodes: 4.1 Extract_claim, 5.1 Extract_Stock_Risk, 4.2 Investigate_claim , 5.2 Invstigate_stock, 4.5 Policy_check_claim, 5.5 Policy_check_stock
![alt text](image-3.png) >

## Rules
- Facts come from tools that read `data/`. The model never writes a batch number, date,
  quantity or amount that did not come from a tool result.
- Business rules (claim windows, quantity limits, thresholds) live in plain Python in
  `agent/rules.py`, each with a pytest test.
- One small change per task. Run `pytest -q` after each change. Do not touch files the task
  does not need.
- Do not add a database, a vector store, a new framework or a new folder without asking.
- The frontend stays in `public/` as plain HTML, CSS and JavaScript.
- Secrets live only in `.env` locally and in Vercel environment variables. Never commit them.
- If a rule is exact like a window, cap, sum or join , use Plain Python node, with a test.
- Must the model fill a form your code acts on? use Structured output with a schema
- Are there several independent checks? use Parallel nodes, one key each
- Do different cases need different handling? use Conditional edges
- Does the next lookup depend on the last answer? use Tool loop, with a trip cap
- A named person decides when the the outcome is escalate or needs human to review

- What a Plain python code does:
Every exact fact: batch, date, quantity, price
Every rule with a number in it
Joins between files, sums and windows
Routing: approve, reject, send to a person
Refusing when a record is not found

- What Model does:
Read a messy stockist email into fields
Classify into a fixed list of labels
Choose the next lookup in a tool loop
Explain a decision in plain language
Nothing that a formula can do

## Code map
agent/state.py (GraphState), agent/nodes/*.py (one node per file), agent/tools/*.py (4.3 / 5.3 tools),
agent/rules.py + agent/policy.py (all numbers and decisions), agent/graph.py (wiring), agent/llm.py (gpt-4o-mini).

## How to run
pip install -r requirements.txt uvicorn pytest httpx
pytest -q
uvicorn app:app --reload

## Current task
<Paste the slice you are working on, with what "done" means.>
- Design end-to-end workflow implementation: DONE (27 tests pass; live-checked on 8 sample questions)
- Claims-mailbox emails (EML-), multi-line claims, NEED_INFO / PARTIAL statuses, invoice-based stockist/batch fill,
  missing/invalid invoice escalation, expiry WARN: DONE
- Stock: dispatch uses invoiced batches first, short supply and cover gap valued at PTS, NOT_STOCKED, fact_lookup (INFO): DONE
- UI: header bar, 3 sample cards (load, then Ask), panels, trace timeline, evidence cards: DONE
- Status: 57 tests pass (`pytest -q`). ARCHITECTURE.md sections 5-6 list the rules and UI added after the first build.
