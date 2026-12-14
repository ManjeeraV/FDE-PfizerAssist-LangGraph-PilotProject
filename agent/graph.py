"""Pfizer Assist Workflow (image-3.png) as a LangGraph StateGraph."""
from langchain_core.messages import ToolMessage
from langgraph.graph import END, START, StateGraph

from agent.usage import UsageTracker

from agent.nodes.claim_tools_node import claim_tools
from agent.nodes.clm_investigate_router import clm_investigate_router
from agent.nodes.escalate_claim import escalate_claim
from agent.nodes.escalate_stock import escalate_stock
from agent.nodes.extract_claim import extract_claim
from agent.nodes.extract_stock_risk import extract_stock_risk
from agent.nodes.gate import gate
from agent.nodes.input_message import input_message
from agent.nodes.investigate_claim import investigate_claim
from agent.nodes.investigate_stock import investigate_stock
from agent.nodes.policy_check_claim import policy_check_claim, route_after_claim_policy
from agent.nodes.policy_check_stock import policy_check_stock, route_after_stock_policy
from agent.nodes.query_router import query_router
from agent.nodes.reject import reject
from agent.nodes.respond_claim import respond_claim
from agent.nodes.respond_stock import respond_stock
from agent.nodes.stk_investigate_router import stk_investigate_router
from agent.nodes.stock_tools_node import stock_tools
from agent.state import GraphState


def build_graph():
    g = StateGraph(GraphState)
    for name, fn in [("input_message", input_message), ("gate", gate), ("reject", reject),
                     ("extract_claim", extract_claim), ("investigate_claim", investigate_claim),
                     ("claim_tools", claim_tools), ("policy_check_claim", policy_check_claim),
                     ("respond_claim", respond_claim), ("escalate_claim", escalate_claim),
                     ("extract_stock_risk", extract_stock_risk), ("investigate_stock", investigate_stock),
                     ("stock_tools", stock_tools), ("policy_check_stock", policy_check_stock),
                     ("respond_stock", respond_stock), ("escalate_stock", escalate_stock)]:
        g.add_node(name, fn)

    g.add_edge(START, "input_message")
    g.add_edge("input_message", "gate")
    g.add_conditional_edges("gate", query_router, ["extract_claim", "extract_stock_risk", "reject"])

    # claim branch 4.x
    g.add_edge("extract_claim", "investigate_claim")
    g.add_conditional_edges("investigate_claim", clm_investigate_router, ["claim_tools", "policy_check_claim", "escalate_claim"])
    g.add_edge("claim_tools", "investigate_claim")  # loop back
    g.add_conditional_edges("policy_check_claim", route_after_claim_policy, ["respond_claim", "escalate_claim"])

    # stock branch 5.x
    g.add_edge("extract_stock_risk", "investigate_stock")
    g.add_conditional_edges("investigate_stock", stk_investigate_router, ["stock_tools", "policy_check_stock", "escalate_stock"])
    g.add_edge("stock_tools", "investigate_stock")  # loop back
    g.add_conditional_edges("policy_check_stock", route_after_stock_policy, ["respond_stock", "escalate_stock"])

    for n in ("reject", "respond_claim", "escalate_claim", "respond_stock", "escalate_stock"):
        g.add_edge(n, END)
    return g.compile()


graph = build_graph()


def _rows(findings: dict) -> list:
    if not findings:
        return []
    if "rows" in findings:
        return findings["rows"][:200]
    if "lines" in findings:
        out = []  # one row per batch, FEFO order: invoiced batches, then CFA stock, then other CFAs
        for l in findings["lines"]:
            head = {"sku_code": l["sku_code"], "required_packs": l["required_packs"], "short_packs": l["short_packs"]}
            inv = [{"cnf_code": findings.get("cnf_code"), "batch_no": p["batch_no"], "expiry_date": p["expiry_date"],
                    "days_to_expiry": p.get("days_to_expiry"), "rsl_pct": p.get("rsl_pct"),
                    "allocate_packs": p["qty"], "status": "INVOICED"} for p in l["picks"] if p["source"] == "invoiced"]
            batches = inv + l.get("available_batches", []) + l.get("other_cfa_batches", [])
            if not inv and not l.get("available_batches"):
                batches = [{"cnf_code": findings.get("cnf_code"), "status": "NO STOCK of this SKU at the billing CFA"}] + batches
            out += [{**head, **b} for b in batches]
        # same columns on every row (the UI takes its columns from the first row), expiry next to batch
        cols = ["sku_code", "required_packs", "short_packs", "cnf_code", "batch_no", "expiry_date", "days_to_expiry",
                "rsl_pct", "on_hand_packs", "allocate_packs", "status"]
        return [{c: r.get(c, "") for c in cols} for r in out]
    if "excess_packs" in findings:  # allocation check: one summary row
        return [{k: v for k, v in findings.items() if k not in ("found", "derived")}]
    return []


def run_question(question: str) -> dict:
    usage = UsageTracker()
    s = graph.invoke({"question": question}, {"recursion_limit": 40, "callbacks": [usage]})
    f = s.get("findings") or {}
    return {
        "answer": s.get("answer", ""),
        "query_type": s.get("query_type"),
        "status": s.get("claim_status") or s.get("stock_risk"),
        "value_inr": f.get("value_at_pts") if s.get("query_type") == "claim" else s.get("stock_risk_value_inr"),
        "reason_codes": s.get("reason_codes") or [],
        "checks": f.get("checks", []),
        "rows": _rows(f),
        "findings": {k: v for k, v in f.items() if k not in ("rows", "checks")},
        "next_action": s.get("next_action"),
        "escalate_to": s.get("escalate_to"),
        "explanation": s.get("explanation"),
        "evidence": s.get("evidence", []),
        "trace": s.get("trace", []),
        "model_calls": (s.get("claim_trips", 0) or 0) + (s.get("stock_trips", 0) or 0),
        "tokens": usage.summary(),
    }
