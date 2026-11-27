"""5.1 extract_stock_risk (model, structured output): CFA, city, SKU, batch, invoice and the stock intent."""
from agent.nodes import common
from agent.state import StockQuery

SYSTEM = """Classify the stock question into one intent and extract codes exactly as written (null if absent).
Intents: shelf_life_lt_60pct (batches below 60% remaining shelf life), fefo_violation (shipments not picked FEFO),
dispatch_batches (which batches to dispatch for an invoice/order), expiry_lt_60d (stock with < 60 days to expiry),
allocation_excess (validate allocation / excess stock at a CFA), stock_position (stockout / low / high cover).
CFA codes look like CF-N01; known cities: Gurugram, Lucknow, Kolkata, Bhiwandi, Chennai, Hyderabad."""


def extract_stock_risk(state: dict) -> dict:
    q = common.get_llm().with_structured_output(StockQuery).invoke([("system", SYSTEM), ("human", state["question"])])
    data = q.model_dump() if hasattr(q, "model_dump") else dict(q)
    return {"stock_query": data, "trace": [f"5.1 extract_stock_risk: {({k: v for k, v in data.items() if v})}"]}
