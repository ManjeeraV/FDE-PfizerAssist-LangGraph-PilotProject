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
