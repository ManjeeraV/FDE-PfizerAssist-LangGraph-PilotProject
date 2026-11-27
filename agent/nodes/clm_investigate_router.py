"""4.4 clm_investigate_router (conditional edge): tool_calls -> tools; trip cap hit -> escalate; else policy check."""
from agent.nodes.common import MAX_TRIPS


def clm_investigate_router(state: dict) -> str:
    has_calls = bool(getattr(state["messages"][-1], "tool_calls", None))
    if has_calls and state.get("claim_trips", 0) >= MAX_TRIPS:
        return "escalate_claim"
    return "claim_tools" if has_calls else "policy_check_claim"
