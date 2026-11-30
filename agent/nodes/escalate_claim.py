"""4.7 Escalate (plain code): hand the claim to a named person with the reason."""
from agent import policy as P
from agent.nodes.common import MAX_TRIPS


def escalate_claim(state: dict) -> dict:
    if state.get("claim_status") != "ESCALATE":  # reached from the trip cap
        owner = P.OWNERS["claims"]
        reason = f"Investigation hit the {MAX_TRIPS}-trip cap without enough facts to decide."
        status = "ESCALATE"
    else:
        owner = state.get("escalate_to") or P.OWNERS["claims"]
        reason = state.get("claim_reason")
        status = "ESCALATE"
    f = state.get("findings") or {}
    if f.get("line_results"):  # multi-line claim: say which lines need the owner
        reason = (reason or "") + "\n" + "\n".join(f"- L{r['line']} batch {r['batch_no']}: {r['status']} - {r['issues']}"
                                                   for r in f["rows"])
    checks = "\n".join(f"- [{c['result']}] {c['check']}: {c['detail']} ({c['ref']})" for c in f.get("checks", []))
    ans = (f"Claim status: ESCALATE to {owner}\n\nReason: {reason}\n\n{state.get('explanation', '')}\n\n{checks}\n\n"
           "Next action: the named owner reviews the evidence and decides; nothing is written to any system.")
    return {"claim_status": status, "escalate_to": owner, "escalation_reason": reason, "answer": ans,
            "next_action": state.get("next_action") or "Named owner to decide.", "trace": [f"4.7 escalate_claim -> {owner}"]}
