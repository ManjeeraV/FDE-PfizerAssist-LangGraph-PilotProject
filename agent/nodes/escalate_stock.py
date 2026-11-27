"""5.7 Escalate (plain code): hand a high-risk stock finding to a named person."""
from agent import policy as P
from agent.nodes.common import MAX_TRIPS


def escalate_stock(state: dict) -> dict:
    owner = state.get("escalate_to") or P.OWNERS["supply_chain"]
    if not state.get("stock_risk"):
        reason = f"Investigation hit the {MAX_TRIPS}-trip cap without enough facts."
        risk, value = "UNKNOWN", 0
    else:
        reason = f"{state['stock_risk']} risk ({', '.join(state.get('reason_codes') or [])})"
        risk, value = state["stock_risk"], state.get("stock_risk_value_inr", 0)
    ans = (f"Stock risk: {risk} | Value at PTS: INR {value:,.2f}\nESCALATE to {owner}: {reason}\n\n"
           f"{state.get('explanation', '')}\n\nNext action: {state.get('next_action') or 'Named owner to decide.'}")
    return {"escalate_to": owner, "escalation_reason": reason, "stock_risk": risk, "answer": ans,
            "trace": [f"5.7 escalate_stock -> {owner}"]}
