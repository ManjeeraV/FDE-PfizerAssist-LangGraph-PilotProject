"""5.4 stk_investigate_router (conditional edge): tool_calls -> tools; trip cap hit -> escalate; else policy check."""
from agent.nodes.common import MAX_TRIPS


def stk_investigate_router(state: dict) -> str:
    has_calls = bool(getattr(state["messages"][-1], "tool_calls", None))
    if has_calls and state.get("stock_trips", 0) >= MAX_TRIPS:
        return "escalate_stock"
    return "stock_tools" if has_calls else "policy_check_stock"
