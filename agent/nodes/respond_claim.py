"""4.6 Respond (plain code): claim answer with status, reasons, evidence references and next action."""


def respond_claim(state: dict) -> dict:
    f = state.get("findings") or {}
    lines = [f"Claim status: {state.get('claim_status')}", "", state.get("explanation", ""), ""]
    if f.get("line_results"):  # multi-line claim
        lines.append(f"Approved value at PTS: INR {f['value_at_pts']:,.2f} of INR {f['total_claimed_at_pts']:,.2f} claimed")
        lines += ["Lines:"] + [f"- L{r['line']} {r['product'] or ''} batch {r['batch_no']} qty {r['qty_claimed']}: {r['status']}"
                               + (f" (INR {r['value_at_pts']:,.2f})" if r["value_at_pts"] is not None else "") for r in f["rows"]]
        lines.append("")
    elif f.get("value_at_pts") is not None:
        lines.append(f"Value at current PTS: INR {f['value_at_pts']:,.2f}")
    if f.get("register"):
        lines.append(f"Register: {f['register']}")
    lines += ["Checks:"] + [f"- [{c['result']}] {c['check']}: {c['detail']} ({c['ref']})" for c in f.get("checks", [])]
    lines += ["", f"Next action: {state.get('next_action')}"]
    return {"answer": "\n".join(lines), "trace": ["4.6 respond_claim"]}
