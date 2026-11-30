"""4.2 investigate_claim (model + bound tools): decide which lookup to run next to gather claim facts."""
from langchain_core.messages import SystemMessage

from agent.nodes import common
from agent.tools import CLAIM_TOOLS

SYSTEM = """You gather facts for a stockist expiry/NE claim at Pfizer Limited (General Medicines).
Extracted fields: {fields}
Use the tools to collect: the claim record (if a claim number is given), the batch, the invoice lines for the
stockist+batch (billed + free packs), and earlier claims on the same stockist+batch. If the batch is unknown, try
lookup_sku with the product words. Call several tools at once when they are independent.
When you have the facts (or a record is not found), reply with a one-line summary and NO tool calls.
Never invent a batch, date, quantity or amount."""


def investigate_claim(state: dict) -> dict:
    llm = common.get_llm().bind_tools(CLAIM_TOOLS)
    fields = state.get("claim_lines") if len(state.get("claim_lines") or []) > 1 else state.get("claim_fields")
    reply = llm.invoke([SystemMessage(SYSTEM.format(fields=fields)), *state["messages"]])
    trips = state.get("claim_trips", 0) + 1
    calls = [c["name"] for c in (getattr(reply, "tool_calls", None) or [])]
    return {"messages": [reply], "claim_trips": trips, "trace": [f"4.2 investigate_claim trip {trips}: {calls or 'done'}"]}
