from agent.tools.claim_tools import batch_record, find_duplicate_claims, lookup_claim
from agent.tools.stock_tools import get_allocation_share, get_cnf_stock


def test_known_batch_is_found():
    assert batch_record("  k2300101 ")["sku_code"] == "PFL1001"


def test_unknown_batch_is_reported_not_invented():
    assert batch_record("ZZ999")["found"] is False


def test_claim_lookup_and_duplicates():
    assert lookup_claim.invoke({"claim_no": "CLM-2609-03036"})["found"] is True
    assert "count" in find_duplicate_claims.invoke({"stockist_code": "STK0041", "batch_no": "H2450713"})


def test_unknown_cfa_is_refused():
    assert get_cnf_stock.invoke({"cnf_code": "CN-101"})["found"] is False
    assert get_allocation_share.invoke({"cnf_code": "CN-101", "sku_code": "SK1234"})["found"] is False


def test_null_optional_args_use_tool_defaults():
    from langchain_core.messages import AIMessage
    from agent.nodes.common import run_tool_calls
    from agent.tools import STOCK_TOOLS
    msg = AIMessage(content="", tool_calls=[{"name": "get_fefo_batches", "id": "1",
                                             "args": {"cnf_code": None, "city": None, "sku_code": None}}])
    out = run_tool_calls({"messages": [msg]}, STOCK_TOOLS, "5.3 stock_tools")
    assert "error" not in out["evidence"][0]["result"]
