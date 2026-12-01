"""End-to-end graph and API runs with a fake model. No key, no cost."""
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

import agent.nodes.common as common
from app import app


class FakeLLM:
    """Plays every model role: structured extraction, tool choice, explanation."""

    def __init__(self, extract=None, tool_calls=None, loop_forever=False):
        self.extract, self.tool_calls, self.loop_forever, self.n = extract, tool_calls or [], loop_forever, 0
        self.mode = None

    def with_structured_output(self, schema):
        fake = FakeLLM(); fake.mode, fake.schema, fake.extract = "struct", schema, self.extract
        return fake

    def bind_tools(self, tools):
        self.mode = "tools"
        return self

    def invoke(self, messages):
        if self.mode == "struct":
            return self.schema(**self.extract)
        if self.mode == "tools":
            self.n += 1
            if self.loop_forever or self.n == 1:
                return AIMessage(content="", tool_calls=[{**c, "id": f"t{self.n}{i}"} for i, c in enumerate(self.tool_calls)])
            return AIMessage(content="Facts gathered.")
        return AIMessage(content="Explanation.")


def _use(monkeypatch, fake):
    def factory():
        fake.mode = None
        return fake
    monkeypatch.setattr(common, "get_llm", factory)


def _ask(q):
    r = TestClient(app).post("/api/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def test_claim_branch_runs_tools_and_policy(monkeypatch):
    _use(monkeypatch, FakeLLM(extract={"intent": "review", "claim_no": "CLM-2606-02867"},
                              tool_calls=[{"name": "lookup_claim", "args": {"claim_no": "CLM-2606-02867"}}]))
    d = _ask("Review claim CLM-2606-02867")
    assert d["query_type"] == "claim" and d["status"] == "REJECT"
    assert d["evidence"][0]["tool"] == "lookup_claim"
    assert any("4.5 policy_check_claim" in t for t in d["trace"])


def test_claim_without_invoice_escalates_to_area_manager(monkeypatch):
    _use(monkeypatch, FakeLLM(extract={"intent": "review", "stockist_code": "STK0043", "batch_no": "D2500228", "qty_claimed": 5,
                                       "claim_date": "2026-09-20", "claim_type": "Near expiry"}))
    d = _ask("Review this claim from STK0043 for batch D2500228, 5 strips, no invoice")
    assert d["status"] in ("ESCALATE", "REJECT")
    if d["status"] == "ESCALATE":
        assert "Area Manager" in d["escalate_to"]


def test_max_trips_escalates(monkeypatch):
    _use(monkeypatch, FakeLLM(extract={"intent": "review", "claim_no": "CLM-2609-03036"}, loop_forever=True,
                              tool_calls=[{"name": "lookup_claim", "args": {"claim_no": "CLM-2609-03036"}}]))
    d = _ask("Review claim CLM-2609-03036")
    assert d["status"] == "ESCALATE" and "trip cap" in d["answer"]


def test_stock_branch_allocation_escalates_high_risk(monkeypatch):
    _use(monkeypatch, FakeLLM(extract={"intent": "allocation_excess", "cnf_code": "CF-E01", "sku_code": "PFL1201"},
                              tool_calls=[{"name": "get_allocation_share", "args": {"cnf_code": "CF-E01", "sku_code": "PFL1201"}}]))
    d = _ask("Validate allocation for excess stock with CnF agent CF-E01, SKU PFL1201")
    assert d["query_type"] == "stock" and d["status"] == "HIGH"
    assert "Vaishali Kapoor" in d["escalate_to"] and d["value_inr"] > 0


def test_stock_unknown_cfa_is_not_invented(monkeypatch):
    _use(monkeypatch, FakeLLM(extract={"intent": "allocation_excess", "cnf_code": "CN-101", "sku_code": "SK1234"}))
    d = _ask("Validate allocation for excess stock with CnF agent CFA: CN-101, SKU: SK1234")
    assert d["status"] == "UNKNOWN" and "NOT_FOUND" in d["reason_codes"]


def test_reject_path_needs_no_model(monkeypatch):
    monkeypatch.setattr(common, "get_llm", lambda: (_ for _ in ()).throw(AssertionError("model called")))
    d = _ask("What's the cricket score?")
    assert d["query_type"] == "reject" and d["model_calls"] == 0


def test_health():
    assert TestClient(app).get("/api/health").json()["ok"] is True


def test_policy_check_stock_fact_lookup_has_no_risk():
    from agent.nodes.policy_check_stock import policy_check_stock
    out = policy_check_stock({"stock_query": {"intent": "fact_lookup", "batch_no": "D2500228"}})
    assert out["stock_risk"] == "INFO" and out["stock_risk_value_inr"] is None and out["escalate_to"] is None
    assert "Expiry date" in out["explanation"]


def test_investigate_claim_adds_standard_lookups_when_model_skips(monkeypatch):
    from langchain_core.messages import AIMessage
    from agent.nodes import common, investigate_claim as ic

    class Silent:
        def bind_tools(self, _): return self
        def invoke(self, _): return AIMessage(content="all facts present")
    monkeypatch.setattr(common, "get_llm", lambda: Silent())
    lines = [{"stockist_code": "STK0056", "batch_no": "J2420408", "invoice_ref": "INV/E01/2504/035116"},
             {"stockist_code": "STK0056", "batch_no": "K2410413", "invoice_ref": "INV/E01/2504/034822"}]
    out = ic.investigate_claim({"messages": [], "claim_lines": lines, "claim_fields": lines[0]})
    names = [c["name"] for c in out["messages"][0].tool_calls]
    assert names.count("lookup_batch") == 2 and names.count("find_duplicate_claims") == 2
    assert names.count("lookup_invoice_lines") == 4 and "auto" in out["trace"][0]
    # once the evidence exists, no more auto calls
    ev = [{"tool": c["name"], "args": c["args"]} for c in out["messages"][0].tool_calls]
    out2 = ic.investigate_claim({"messages": [], "claim_lines": lines, "claim_fields": lines[0], "evidence": ev, "claim_trips": 1})
    assert not getattr(out2["messages"][0], "tool_calls", None)
