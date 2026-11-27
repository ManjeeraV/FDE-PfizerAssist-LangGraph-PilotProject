"""5.3 Tools (ToolNode): run the stock lookups and loop results back to 5.2."""
from agent.nodes.common import run_tool_calls
from agent.tools import STOCK_TOOLS


def stock_tools(state: dict) -> dict:
    return run_tool_calls(state, STOCK_TOOLS, "5.3 stock_tools")
