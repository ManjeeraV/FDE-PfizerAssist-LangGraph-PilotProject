"""4.5 policy_check_claim: rules.py decides (plain Python); the model only explains. Sets claimStatus and claimReason."""
from agent import policy as P
from agent import rules as R
from agent.nodes import common

NEXT = {
    "APPROVE": "Send to Commercial Finance (Neha Bansal) to raise the credit note at PTS within 30 days; C&F to quarantine stock for destruction (SOP 2.6-2.7).",
    "REJECT": "Reject the claim and inform the stockist with the failed check(s) and clause references.",
    "ESCALATE": "Hold. A named person must decide; see escalation owner.",
    "STATUS": "No action unless overdue against the 30-day settlement target.",
}


def policy_check_claim(state: dict) -> dict:
    fields = state.get("claim_fields") or {}
    v = R.evaluate_claim(fields)
    status = v["status"]
    if fields.get("intent") == "status" and v.get("register"):
        status = "STATUS"
    fallback = "; ".join(f"{c['check']}: {c['result']} - {c['detail']} [{c['ref']}]" for c in v["checks"])
    if status == "STATUS":
        system = ("The user asked for a claim's STATUS. First state the status, credit note and settlement days exactly as in "
                  "'register' (that is the official status). Then, separately, list any failed policy checks as an "
                  "'audit flag' for the claims team; do not say the claim was rejected unless register.status is Rejected.")
        payload = {"register": v["register"], "audit_checks": v["checks"], "value_at_pts": v["value_at_pts"]}
    else:
        system = "You explain a claim decision (APPROVE / REJECT / ESCALATE) made by the rules engine for the Pfizer claims team."
        payload = {"decision": status, "intent": fields.get("intent"), **v}
    expl = common.explain(f"{system}\nPolicy:\n{P.CLAIM_POLICY_TEXT}", payload, fallback)
    failed = [c for c in v["checks"] if c["result"] != R.PASS]
    reason = "; ".join(f"{c['detail']} [{c['ref']}]" for c in failed) or "All CO-POL-014 Section 5 checks passed."
    return {"claim_status": status, "claim_reason": reason, "reason_codes": v["reason_codes"], "findings": v,
            "explanation": expl, "next_action": NEXT[status], "escalate_to": v.get("escalate_to"),
            "trace": [f"4.5 policy_check_claim: {status} {v['reason_codes']}"]}


def route_after_claim_policy(state: dict) -> str:
    return "escalate_claim" if state.get("claim_status") == "ESCALATE" else "respond_claim"
