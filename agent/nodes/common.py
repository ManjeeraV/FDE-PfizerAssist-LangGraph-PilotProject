"""Helpers shared by nodes: trip cap, tool execution, model-written explanations."""
import json
import os

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

MAX_TRIPS = int(os.getenv("MAX_TRIPS", "4"))


def get_llm():
    # imported lazily so tests can monkeypatch agent.nodes.common.get_llm
    from agent.llm import get_llm as _g
    return _g()


def to_json(obj, limit: int = 6000) -> str:
    s = json.dumps(obj, default=str)
    return s if len(s) <= limit else s[:limit] + '..."[truncated]"'


def run_tool_calls(state: dict, tools: list, node: str) -> dict:
    """Execute the tool calls on the last AI message. Every result goes to messages and to evidence."""
    by_name = {t.name: t for t in tools}
    msgs, evidence = [], []
    for call in getattr(state["messages"][-1], "tool_calls", []) or []:
        tool = by_name.get(call["name"])
        # the model sends null for optional filters it does not need; drop them so the tool's default ("") applies
        args = {k: v for k, v in (call.get("args") or {}).items() if v is not None}
        try:
            result = tool.invoke(args) if tool else {"error": f"Unknown tool {call['name']}"}
        except Exception as e:  # a bad argument must not crash the graph
            result = {"error": f"{type(e).__name__}: {e}"}
        msgs.append(ToolMessage(content=to_json(result), tool_call_id=call["id"], name=call["name"]))
        evidence.append({"tool": call["name"], "args": call["args"], "result": result})
    return {"messages": msgs, "evidence": evidence,
            "trace": [f"{node}: ran {', '.join(c['tool'] for c in evidence) or 'nothing'}"]}


def explain(system: str, payload: dict, fallback: str) -> str:
    """Model explains a decision already made in code. It must not add numbers. Falls back to plain text."""
    try:
        reply = get_llm().invoke([
            SystemMessage(system + "\nRules: explain only what is in the JSON. Do not invent or change any batch, date, "
                                   "quantity or amount. Cite the policy clause refs given. 3-6 short sentences, plain language."),
            HumanMessage(to_json(payload, 8000)),
        ])
        return (reply.content or "").strip() or fallback
    except Exception:
        return fallback
