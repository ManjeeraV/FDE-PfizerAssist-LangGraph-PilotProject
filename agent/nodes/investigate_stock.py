"""5.2 investigate_stock (model + bound tools): gather batch-expiry and stock-position facts."""
from langchain_core.messages import SystemMessage

from agent.nodes import common
from agent.tools import STOCK_TOOLS

SYSTEM = """You gather facts for a Pfizer supply-chain stock question. Extracted query: {query}
Pick the tools that answer the intent: shelf_life_lt_60pct/expiry_lt_60d -> get_batch_expiry (max_days=60 for
expiry_lt_60d); fefo_violation -> get_fefo_batches; dispatch_batches -> get_dispatch_order; allocation_excess ->
get_allocation_share (+ get_cnf_stock); stock_position -> get_cnf_stock. Use get_sku_master to resolve product names.
If a code is unknown the tool says found=false: stop and say so. When done, reply with a one-line summary and NO
tool calls. Never invent a batch, date, quantity or amount."""


def investigate_stock(state: dict) -> dict:
    llm = common.get_llm().bind_tools(STOCK_TOOLS)
    reply = llm.invoke([SystemMessage(SYSTEM.format(query=state.get("stock_query"))), *state["messages"]])
    trips = state.get("stock_trips", 0) + 1
    calls = [c["name"] for c in (getattr(reply, "tool_calls", None) or [])]
    return {"messages": [reply], "stock_trips": trips, "trace": [f"5.2 investigate_stock trip {trips}: {calls or 'done'}"]}
