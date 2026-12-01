"""4.2 investigate_claim (model + bound tools): decide which lookup to run next to gather claim facts."""
from langchain_core.messages import AIMessage, SystemMessage

from agent.nodes import common
from agent.tools import CLAIM_TOOLS

SYSTEM = """You gather facts for a stockist expiry/NE claim at Pfizer Limited (General Medicines).
Extracted fields: {fields}
Use the tools to collect: the claim record (if a claim number is given), the batch, the invoice lines for the
stockist+batch (billed + free packs), and earlier claims on the same stockist+batch. If the batch is unknown, try
lookup_sku with the product words. Call several tools at once when they are independent.
When you have the facts (or a record is not found), reply with a one-line summary and NO tool calls.
Never invent a batch, date, quantity or amount."""


def _key(name: str, args: dict) -> tuple:
    return (name, tuple(sorted((k, str(v).strip().upper()) for k, v in (args or {}).items() if v not in (None, ""))))


def required_calls(lines: list[dict]) -> list[tuple[str, dict]]:
    """The lookups every claim line needs as evidence: claim record, batch (expiry), invoice, billed qty, earlier claims."""
    out = []
    for f in lines or []:
        stk, bat, inv = f.get("stockist_code"), f.get("batch_no"), f.get("invoice_ref")
        if f.get("claim_no"):
            out.append(("lookup_claim", {"claim_no": f["claim_no"]}))
        if bat:
            out.append(("lookup_batch", {"batch_no": bat}))
        if inv:
            out.append(("lookup_invoice_lines", {"invoice_no": inv}))
        if stk and bat:
            out.append(("lookup_invoice_lines", {"stockist_code": stk, "batch_no": bat}))
            out.append(("find_duplicate_claims", {"stockist_code": stk, "batch_no": bat}))
    seen, uniq = set(), []
    for n, a in out:
        if _key(n, a) not in seen:
            seen.add(_key(n, a))
            uniq.append((n, a))
    return uniq


def investigate_claim(state: dict) -> dict:
    llm = common.get_llm().bind_tools(CLAIM_TOOLS)
    lines = state.get("claim_lines") or ([state["claim_fields"]] if state.get("claim_fields") else [])
    fields = lines if len(lines) > 1 else state.get("claim_fields")
    reply = llm.invoke([SystemMessage(SYSTEM.format(fields=fields)), *state["messages"]])
    trips = state.get("claim_trips", 0) + 1
    calls = [c["name"] for c in (getattr(reply, "tool_calls", None) or [])]
    note = ""
    if not calls and trips < common.MAX_TRIPS:
        # the model stopped early: run the standard lookups it skipped, so batch and invoice facts are always retrieved
        done = {_key(e.get("tool"), e.get("args")) for e in state.get("evidence") or []}
        missing = [(n, a) for n, a in required_calls(lines) if _key(n, a) not in done]
        if missing:
            reply = AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"auto_{trips}_{i}", "type": "tool_call"}
                                                      for i, (n, a) in enumerate(missing)])
            calls = [n for n, _ in missing]
            note = " (auto: standard lookups)"
    return {"messages": [reply], "claim_trips": trips,
            "trace": [f"4.2 investigate_claim trip {trips}{note}: {calls or 'done'}"]}
