"""5.6 Respond (plain code): stock answer with risk, value at PTS, reason codes and next action."""


def respond_stock(state: dict) -> dict:
    f = state.get("findings") or {}
    head = f"Stock risk: {state.get('stock_risk')} | Value at PTS: INR {state.get('stock_risk_value_inr', 0):,.2f}"
    rows = f.get("rows")
    extra = f"\nRows found: {len(rows)} (see table)" if rows is not None else ""
    ans = f"{head}\nReason codes: {', '.join(state.get('reason_codes') or [])}{extra}\n\n{state.get('explanation', '')}\n\nNext action: {state.get('next_action')}"
    return {"answer": ans, "trace": ["5.6 respond_stock"]}
