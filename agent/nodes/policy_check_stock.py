"""5.5 policy_check_stock: rules.py computes facts and sets stockRisk / stockRiskValue; the model explains."""
from agent import data as D
from agent import policy as P
from agent import rules as R
from agent.nodes import common

NEXT = {
    "shelf_life_lt_60pct": "Prioritise these batches in FEFO picks and secondary push; do not bill below 60% RSL to stockists who refuse (CO-POL-014 7.1).",
    "expiry_lt_60d": "Move to restricted (blocked) stock in SAP and plan destruction under 5.6; book against inventory provision (7.2).",
    "fefo_violation": "Ask the CFA for a root-cause report within 7 days (Schedule 4) and confirm WMS batch-picking rules (clause 4.3).",
    "dispatch_batches": "Pick the listed batches in FEFO order; cancel any short quantity (SOP 2.4).",
    "allocation_excess": "Request return of excess to CDC via RDM with Head of Supply Chain approval (SOP 2.5, 10-14 days) and review allocation share.",
    "stock_position": "Rebalance via the next monthly allocation; hold replenishment for HIGH_COVER, prioritise STOCKOUT/LOW_COVER CFAs.",
}


def compute_findings(q: dict) -> dict:
    intent = q.get("intent") or "stock_position"
    raw_cnf = q.get("cnf_code") or q.get("city")
    cnf = D.resolve_cnf(q.get("cnf_code"), q.get("city"))
    if raw_cnf and not cnf:
        return {"found": False, "error": f"CFA '{raw_cnf}' is not one of {sorted(D.cnf_codes())}"}
    sku = q.get("sku_code")
    if sku and D.norm(sku) not in D.skus():
        return {"found": False, "error": f"SKU '{sku}' is not in the SKU master"}
    if intent == "shelf_life_lt_60pct":
        return {"rows": R.batches_below_rsl(cnf, sku)}
    if intent == "expiry_lt_60d":
        return {"rows": R.batches_expiring_within(60, cnf, sku), "next_90_days": len(R.batches_expiring_within(150, cnf, sku))}
    if intent == "fefo_violation":
        return {"rows": R.fefo_violations(cnf, sku)}
    if intent == "dispatch_batches":
        if not q.get("invoice_no"):
            return {"found": False, "error": "An invoice number is needed to plan dispatch batches"}
        return R.dispatch_batches(q["invoice_no"], sku, cnf)
    if intent == "allocation_excess":
        if not (cnf and sku):
            return {"found": False, "error": "A valid CFA and SKU are needed to validate allocation"}
        return {"found": True, **R.allocation_excess(cnf, D.norm(sku))}
    return {"rows": R.stock_position(cnf, sku)}


def policy_check_stock(state: dict) -> dict:
    q = state.get("stock_query") or {}
    intent = q.get("intent") or "stock_position"
    if intent == "fact_lookup":  # a plain question: answer the facts, no risk band or value
        cnf = D.resolve_cnf(q.get("cnf_code"), q.get("city"))
        f = R.stock_facts(q.get("batch_no"), q.get("sku_code"), cnf)
        if f.get("stock"):
            f["rows"] = f["stock"]
        ans = R.describe_stock_facts(f)
        return {"stock_risk": "INFO" if f.get("found") else "NOT_FOUND", "stock_risk_value_inr": None,
                "reason_codes": [], "findings": f, "explanation": ans, "escalate_to": None,
                "next_action": "No action needed: information only." if f.get("found") else "Check the batch or SKU code and ask again.",
                "trace": [f"5.5 policy_check_stock: fact_lookup {'found' if f.get('found') else 'not found'}"]}
    f = compute_findings(q)
    ev = R.evaluate_stock(intent, f)
    summary = {k: v for k, v in f.items() if k != "rows"}
    if "rows" in f:
        summary["row_count"] = len(f["rows"])
        summary["top_rows"] = sorted(f["rows"], key=lambda r: -r.get("exposure_inr", r.get("qty", 0)))[:8]
    fallback = f.get("error") or f"{intent}: {ev['risk']} risk, INR {ev['value_inr']:,.2f} at PTS, {ev['reason_codes']}."
    expl = common.explain(f"You explain a stock-risk finding for Pfizer supply chain. As of {D.as_of()}. Policy:\n{P.STOCK_POLICY_TEXT}",
                          {"intent": intent, "evaluation": ev, "findings": summary}, fallback)
    return {"stock_risk": ev["risk"], "stock_risk_value_inr": ev["value_inr"], "reason_codes": ev["reason_codes"],
            "findings": f, "explanation": expl, "escalate_to": ev["owner"] if ev["escalate"] else None,
            "next_action": NEXT.get(intent, "") if f.get("found", True) else "Check the code and ask again.",
            "trace": [f"5.5 policy_check_stock: {ev['risk']} INR {ev['value_inr']:,.0f} {ev['reason_codes']}"]}


def route_after_stock_policy(state: dict) -> str:
    return "escalate_stock" if state.get("escalate_to") else "respond_stock"
