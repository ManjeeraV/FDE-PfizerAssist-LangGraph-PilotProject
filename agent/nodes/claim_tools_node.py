"""4.3 Tools (ToolNode): run the claim lookups and loop results back to 4.2."""
from agent.nodes.common import run_tool_calls
from agent.tools import CLAIM_TOOLS


def claim_tools(state: dict) -> dict:
    return run_tool_calls(state, CLAIM_TOOLS, "4.3 claim_tools")
