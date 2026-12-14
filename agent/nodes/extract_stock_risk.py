"""5.1 extract_stock_risk (model, structured output): CFA, city, SKU, batch, invoice and the stock intent."""
import re

from agent.nodes import common
from agent.state import StockQuery

SYSTEM = """Classify the stock question into one intent and extract codes exactly as written (null if absent).
Intents: shelf_life_lt_60pct (batches below 60% remaining shelf life), fefo_violation (shipments not picked FEFO),
dispatch_batches (which batches to dispatch for an invoice/order), expiry_lt_60d (stock with < 60 days to expiry),
allocation_excess (validate allocation / excess stock at a CFA), stock_position (stockout / low / high cover),
fact_lookup (a direct factual question about one batch or SKU, not a risk check: e.g. "what is the expiry date of
batch X", "when was batch X made", "which SKU is batch X", "what is the PTS / shelf life of PFL1002",
"how much stock of PFL1002 is at CF-N01", "tell me about SKU PFL1201", "details of batch D2500228",
"what is PFL1002"). Any general "tell me about / details of / what is" a batch or SKU is fact_lookup, and so is a bare code
with no question (e.g. "SKU PFL1002", "PFL1002", "batch D2500228").
CFA codes look like CF-N01; known cities: Gurugram, Lucknow, Kolkata, Bhiwandi, Chennai, Hyderabad."""


def extract_stock_risk(state: dict) -> dict:
    q = common.get_llm().with_structured_output(StockQuery).invoke([("system", SYSTEM), ("human", state["question"])])
    data = q.model_dump() if hasattr(q, "model_dump") else dict(q)
    # an invoice number typed in the question is an exact fact: take it from the text, never from the model
    inv = re.search(r"\bINV/[A-Z0-9]+/\d{4}/\d+\b", state["question"], re.I)
    if inv:
        data["invoice_no"] = inv.group(0).upper()
    return {"stock_query": data, "trace": [f"5.1 extract_stock_risk: {({k: v for k, v in data.items() if v})}"]}
