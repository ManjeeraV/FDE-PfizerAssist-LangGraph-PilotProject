"""4.5 policy_check_claim: rules.py decides (plain Python); the model only explains. Sets claimStatus and claimReason."""
from agent import policy as P
from agent import rules as R
from agent.nodes import common

NEXT = {
    "APPROVE": "Send to Commercial Finance (Neha Bansal) to raise the credit note at PTS within 30 days; C&F to quarantine stock for destruction (SOP 2.6-2.7).",
    "REJECT": "Reject the claim and inform the stockist with the failed check(s) and clause references.",
    "ESCALATE": "Hold. A named person must decide; see escalation owner.",
    "STATUS": "No action unless overdue against the 30-day settlement target.",
    "NEED_INFO": "Ask the user for the missing details and run the check again.",
    "PARTIAL": "Raise the credit note only for the approved lines; inform the stockist which lines are rejected and why.",
}


def _multi(lines: list) -> dict:
    """Several claim lines in one query: rules decide each line; the model only explains the summary."""
    v = R.evaluate_claims(lines)
    status = v["status"]
    summary = ", ".join(f"{n} {s.lower()}" for s, n in v["summary"].items())
    head = (f"{len(lines)} claim lines: {summary}. Approved value at PTS INR {v['value_at_pts']:,.2f} "
            f"of INR {v['total_claimed_at_pts']:,.2f} claimed.")
    per_line = "\n".join(f"- Line {r['line']} {r['product'] or ''} batch {r['batch_no']} qty {r['qty_claimed']}: "
                         f"{r['status']} - {r['issues']}" for r in v["rows"])
    fallback = f"{head}\n{per_line}"
    if status == "NEED_INFO":
        expl = fallback
    else:
        expl = common.explain("You explain a multi-line stockist claim decided line by line by the rules engine. "
                              "Give the overall result, then one short sentence per line with its status and reason. "
                              f"Use only the numbers given.\nPolicy:\n{P.CLAIM_POLICY_TEXT}",
                              {"overall": status, "summary": v["summary"], "lines": v["rows"],
                               "approved_value_at_pts": v["value_at_pts"]}, fallback)
    nxt = NEXT[status] + (f" Missing: {', '.join(v['missing'])}." if status == "NEED_INFO" else "")
    reason = head + " " + "; ".join(f"L{r['line']} {r['status']}: {r['issues']}" for r in v["rows"] if r["status"] != "APPROVE")
    return {"claim_status": status, "claim_reason": reason.strip(), "reason_codes": v["reason_codes"], "findings": v,
            "explanation": expl, "next_action": nxt, "escalate_to": v.get("escalate_to"),
            "trace": [f"4.5 policy_check_claim: {status} over {len(lines)} lines {v['summary']}"]}


def policy_check_claim(state: dict) -> dict:
    lines = state.get("claim_lines") or []
    if len(lines) > 1:
        return _multi(lines)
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
    if status == "NEED_INFO":  # plain code: ask for the missing input, no model call
        ask = ", ".join(m.replace("_", " ").replace("qty", "quantity") for m in v["missing"])
        expl = v["checks"][-1]["detail"] + (" Give the claim date as YYYY-MM-DD." if "claim_date" in v["missing"] else "")
        return {"claim_status": status, "claim_reason": expl, "reason_codes": v["reason_codes"], "findings": v,
                "explanation": expl, "next_action": f"{NEXT[status]} Missing: {ask}.", "escalate_to": None,
                "trace": [f"4.5 policy_check_claim: NEED_INFO missing {v['missing']}"]}
    expl = common.explain(f"{system}\nPolicy:\n{P.CLAIM_POLICY_TEXT}", payload, fallback)
    failed = [c for c in v["checks"] if c["result"] != R.PASS]
    reason = "; ".join(f"{c['detail']} [{c['ref']}]" for c in failed) or "All CO-POL-014 Section 5 checks passed."
    return {"claim_status": status, "claim_reason": reason, "reason_codes": v["reason_codes"], "findings": v,
            "explanation": expl, "next_action": NEXT[status], "escalate_to": v.get("escalate_to"),
            "trace": [f"4.5 policy_check_claim: {status} {v['reason_codes']}"]}


def route_after_claim_policy(state: dict) -> str:
    return "escalate_claim" if state.get("claim_status") == "ESCALATE" else "respond_claim"
