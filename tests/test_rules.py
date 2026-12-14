"""One test per business rule in agent/rules.py. No API key needed."""
from datetime import date

from agent import data as D
from agent import rules as R


def test_near_expiry_window_pass_and_fail():
    exp = date(2026, 12, 31)
    assert R.check_window("Near expiry", date(2026, 11, 1), exp, None)["result"] == "PASS"
    assert R.check_window("Near expiry", date(2026, 9, 1), exp, None)["result"] == "FAIL"   # too early


def test_expired_window_hard_stop_after_90_days():
    exp = date(2026, 6, 30)
    assert R.check_window("Expired", date(2026, 9, 27), exp, None)["result"] == "PASS"
    assert R.check_window("Expired", date(2026, 9, 29), exp, None)["result"] == "FAIL"


def test_transit_claims_within_7_days_of_invoice():
    inv = date(2026, 9, 1)
    assert R.check_window("Short supply", date(2026, 9, 8), None, inv)["result"] == "PASS"
    assert R.check_window("Breakage in transit", date(2026, 9, 9), None, inv)["result"] == "FAIL"


def test_missing_invoice_ref_is_a_gap_for_area_manager():
    assert R.check_invoice("", "STK0001", "K2300101")[0]["result"] == "GAP"


def test_quantity_cap_includes_free_packs_and_earlier_claims():
    billed = {"invoiced": 100, "free": 10, "total": 110, "invoices": []}
    assert R.check_quantity(110, billed, [])["result"] == "PASS"
    assert R.check_quantity(60, billed, [{"qty_claimed": 60}])["result"] == "FAIL"


def test_valuation_at_pts():
    chk, value = R.check_value(10, "PFL1001", 714.0)
    assert value == 714.0 and chk["result"] == "PASS"
    assert R.check_value(10, "PFL1001", 900.0)[0]["result"] == "FAIL"


def test_unknown_claim_is_rejected_not_invented():
    assert R.evaluate_claim({"claim_no": "CLM-0000-00000"})["reason_codes"] == ["CLAIM_NOT_FOUND"]


def test_late_near_expiry_claim_fails_window():
    v = R.evaluate_claim({"claim_no": "CLM-2606-02867"})  # filed 2026-09-18 on a batch that expired 2026-06-30
    assert v["status"] == "REJECT"
    assert any(c["check"] == "claim_window" and c["result"] == "FAIL" for c in v["checks"])


def test_cover_flags():
    assert R.cover_flag(0, 100)[0] == "STOCKOUT"
    assert R.cover_flag(50, 100)[0] == "LOW_COVER"
    assert R.cover_flag(300, 100)[0] == "HIGH_COVER"
    assert R.cover_flag(150, 100)[0] == "NORMAL"


def test_at_risk_projection_uses_fefo_and_60_day_block():
    as_of = date(2026, 9, 30)
    rows = [{"cnf_code": "CF-X", "cnf_city": "X", "sku_code": "PFL1001", "batch_no": "ZZ1", "expiry_date": "2026-12-29",
             "qty_on_hand_packs": 500, "avg_monthly_outward_packs": 100}]
    r = R.project_at_risk(rows, as_of)[0]   # 90 days left -> ~1 month sellable before block -> ~400 at risk
    assert 390 <= r["projected_at_risk_packs"] <= 410
    assert r["exposure_inr"] == round(r["projected_at_risk_packs"] * 71.4, 2)


def test_dispatch_plan_excludes_short_rsl_and_is_fefo_sorted():
    inv = next(s["invoice_no"] for s in D.sales() if s["invoice_date"] == "2026-09-30")
    plan = R.dispatch_batches(inv)
    assert plan["found"]
    for line in plan["lines"]:
        exps = [p["expiry_date"] for p in line["picks"]]
        assert exps == sorted(exps)
        assert all(p["days_to_expiry"] >= 60 and p["rsl_pct"] >= 60 for p in line["picks"])


def test_dispatch_lists_available_batches_fefo_and_other_cfas_when_short():
    # INV/N01/2609/083308: PFL1002, no CFA holds stock -> whole order short, nothing to transfer
    l = R.dispatch_batches("INV/N01/2609/083308")["lines"][0]
    assert l["available_batches"] == [] and l["other_cfa_batches"] == [] and l["short_packs"] == 475
    # INV/N02/2609/083986: PFL1004, CF-N02 empty; eligible stock elsewhere listed in FEFO order
    l = R.dispatch_batches("INV/N02/2609/083986")["lines"][0]
    exps = [b["expiry_date"] for b in l["other_cfa_batches"]]
    assert exps and exps == sorted(exps) and "CF-N02" not in {b["cnf_code"] for b in l["other_cfa_batches"]}
    assert all(b["rsl_pct"] >= 60 and b["days_to_expiry"] >= 60 for b in l["other_cfa_batches"])


def test_extract_stock_takes_invoice_from_question_not_model(monkeypatch):
    from agent.nodes import common, extract_stock_risk as X
    from agent.state import StockQuery

    class Fake:  # model returns a wrong invoice number
        def with_structured_output(self, _):
            return self
        def invoke(self, _):
            return StockQuery(intent="dispatch_batches", invoice_no="INV/N02/2609/083986")
    monkeypatch.setattr(common, "get_llm", lambda: Fake())
    out = X.extract_stock_risk({"question": "Batches for dispatch for invoice INV/N01/2609/083308"})
    assert out["stock_query"]["invoice_no"] == "INV/N01/2609/083308"


def test_fefo_breaches_concentrated_at_kolkata():
    assert {v["cnf_code"] for v in R.fefo_violations()} == {"CF-E01"}


def test_allocation_excess_against_two_month_ceiling():
    a = R.allocation_excess("CF-E01", "PFL1201")
    assert a["excess_packs"] == max(0, round(a["on_hand_packs"] - a["ceiling_packs_2_months"]))
    assert R.evaluate_stock("allocation_excess", a)["risk"] == "HIGH"


def test_batch_given_ignores_product_shorthand():
    from agent import data as D
    from agent.rules import evaluate_claim
    r = next(r for r in D.sales() if r["invoiced_qty"] > 5)
    out = evaluate_claim({"stockist_code": r["stockist_code"], "batch_no": r["batch_no"], "qty_claimed": 1,
                          "sku_code": "Amox-Clav 625", "invoice_ref": r["invoice_no"]})
    assert all(c["check"] != "sku_batch_match" for c in out["checks"])
    assert out["claim"]["sku_code"] == r["sku_code"]


def test_no_batch_and_multi_batch_invoice_asks_for_batch():
    from collections import defaultdict
    from agent import data as D
    from agent.rules import evaluate_claim
    inv = next((k, v) for k, v in D.sales_by_invoice().items() if len({x["batch_no"] for x in v}) > 1)
    out = evaluate_claim({"stockist_code": inv[1][0]["stockist_code"], "qty_claimed": 1,
                          "sku_code": "Amlo 5", "invoice_ref": inv[0]})
    assert out["status"] == "NEED_INFO" and "batch_no" in out["missing"] and len(out["batch_options"]) > 1
    assert "(" in out["checks"][0]["detail"]  # options show SKU description


def test_no_batch_single_batch_invoice_resolves():
    from agent import data as D
    from agent.rules import evaluate_claim
    inv = next((k, v) for k, v in D.sales_by_invoice().items() if len({x["batch_no"] for x in v}) == 1)
    out = evaluate_claim({"stockist_code": inv[1][0]["stockist_code"], "qty_claimed": 1, "invoice_ref": inv[0]})
    assert out["claim"]["batch_no"] == inv[1][0]["batch_no"]


def test_missing_claim_date_asks_instead_of_defaulting():
    from agent import data as D
    from agent.rules import evaluate_claim
    r = next(r for r in D.sales() if r["invoiced_qty"] > 5)
    out = evaluate_claim({"stockist_code": r["stockist_code"], "batch_no": r["batch_no"], "qty_claimed": 1,
                          "invoice_ref": r["invoice_no"]})
    assert out["status"] == "NEED_INFO" and out["missing"] == ["claim_date"]
    assert out["checks"][-1]["result"] == "GAP" and "claim date" in out["checks"][-1]["detail"]


def test_missing_inputs_listed_together_and_stockist_from_invoice():
    from agent import data as D
    from agent.rules import evaluate_claim
    inv0 = next(k for k, v in D.sales_by_invoice().items()
                if len({x["stockist_code"] for x in v}) > 1 or len({x["batch_no"] for x in v}) > 1)
    out = evaluate_claim({"sku_code": "Amox-Clav 625", "invoice_ref": inv0})
    assert out["status"] == "NEED_INFO" and out["escalate_to"] is None
    assert {"qty_claimed", "claim_date"} <= set(out["missing"])
    inv, rows = next((k, v) for k, v in D.sales_by_invoice().items() if len({x["stockist_code"] for x in v}) == 1)
    out = evaluate_claim({"invoice_ref": inv, "batch_no": rows[0]["batch_no"], "qty_claimed": 1})
    assert out["claim"]["stockist_code"] == rows[0]["stockist_code"]
    assert out["missing"] == ["claim_date"]


def test_missing_invoice_escalates_to_area_manager():
    from agent import policy as P
    from agent.rules import evaluate_claim
    out = evaluate_claim({"stockist_code": "STK0043", "product": "Amlo 5", "qty_claimed": 168, "claim_date": "2026-10-01"})
    assert out["status"] == "ESCALATE" and out["escalate_to"] == P.OWNERS["area_manager"]
    assert out["reason_codes"][0] == "INVOICE_MISSING" and "batch_no" in out["missing"]


def test_invalid_invoice_escalates_to_area_manager():
    from agent.rules import evaluate_claim
    out = evaluate_claim({"stockist_code": "STK0043", "batch_no": "D2500228", "qty_claimed": 5,
                          "claim_date": "2026-10-01", "invoice_ref": "INV/N02/0000/000000"})
    assert out["status"] == "ESCALATE" and out["reason_codes"][0] == "INVOICE_INVALID"


def test_expiry_mismatch_warns_and_uses_batch_expiry():
    from datetime import date
    from agent import data as D
    from agent.rules import check_batch
    b = next(iter(D.batches().values()))
    chk, rec = check_batch(None, b["batch_no"], date(2000, 1, 31))
    assert chk["check"] == "expiry_match" and chk["result"] == "WARN" and rec["batch_no"] == b["batch_no"]


def test_blank_claim_value_is_not_zero():
    from agent import data as D
    from agent.rules import evaluate_claim
    assert D.claims_by_no()["CLM-2608-02345"]["claim_value_inr"] is None
    v = evaluate_claim({"claim_no": "CLM-2608-02345"})
    pv = next(c for c in v["checks"] if c["check"] == "pts_valuation")
    assert pv["result"] == "PASS" and "Claimed INR 0" not in pv["detail"]


def test_register_claim_date_wins_over_input_date():
    from agent.rules import evaluate_claim
    v = evaluate_claim({"claim_no": "CLM-2608-02345", "claim_date": "2026-10-01"})
    assert v["claim"]["claim_date"] == "2026-08-25"


def test_multi_line_claim_evaluates_each_line():
    from agent.rules import evaluate_claims
    head = {"stockist_code": "STK0056", "claim_date": "2026-10-05", "claim_type": "Expired"}
    lines = [{**head, "product": "Pregabalin 75", "batch_no": "J2420408", "qty_claimed": 142, "invoice_ref": "INV/E01/2504/035116"},
             {**head, "product": "Iron folic", "batch_no": "K2410413", "qty_claimed": 134, "invoice_ref": "INV/E01/2504/034822"},
             {**head, "product": "Linezolid 600", "batch_no": "J2400578", "qty_claimed": 42, "invoice_ref": "INV/E01/2504/035037"}]
    v = evaluate_claims(lines)
    assert [r["line"] for r in v["rows"]] == [1, 2, 3]
    assert [r["batch_no"] for r in v["rows"]] == ["J2420408", "K2410413", "J2400578"]
    assert sum(v["summary"].values()) == 3
    assert v["status"] in ("APPROVE", "REJECT", "PARTIAL", "ESCALATE", "NEED_INFO")
    assert all(c["check"].startswith("L") for c in v["checks"])


def test_multi_line_overall_status_priority():
    from agent import rules as R
    orig = R.evaluate_claim
    try:
        seq = iter(["APPROVE", "REJECT"])
        R.evaluate_claim = lambda f: {"status": next(seq), "reason_codes": [], "checks": [], "claim": f, "value_at_pts": 10.0}
        assert R.evaluate_claims([{}, {}])["status"] == "PARTIAL"
        seq = iter(["APPROVE", "ESCALATE"])
        assert R.evaluate_claims([{}, {}])["status"] == "ESCALATE"
    finally:
        R.evaluate_claim = orig


def test_fully_invoiced_order_is_not_short():
    from agent import rules as R
    r = R.dispatch_batches("INV/N01/2609/083843")
    l = r["lines"][0]
    assert l["short_packs"] == 0 and [p["batch_no"] for p in l["picks"]] == ["G2600117"]
    codes = R.evaluate_stock("dispatch_batches", r)["reason_codes"]
    assert "SHORT_SUPPLY" not in codes


def test_short_dispatch_is_valued_at_pts():
    from agent import rules as R
    ev = R.evaluate_stock("dispatch_batches", R.dispatch_batches("INV/N01/2609/083308"))
    assert "SHORT_SUPPLY" in ev["reason_codes"] and ev["value_inr"] == round(475 * 142.8, 2) and ev["risk"] == "MEDIUM"


def test_not_stocked_is_not_a_stockout():
    from agent.rules import cover_flag
    assert cover_flag(0, 0)[0] == "NOT_STOCKED"
    assert cover_flag(0, 100)[0] == "STOCKOUT"


def test_stock_position_values_cover_gap():
    from agent import rules as R
    rows = R.stock_position("CF-N02", None)
    f = {"rows": rows}
    ev = R.evaluate_stock("stock_position", f)
    assert f["cover_gap_inr"] > 0 and "SALES_AT_RISK_COVER_GAP" in ev["reason_codes"]
    assert ev["value_inr"] == round(f["cover_gap_inr"] + f["expiry_exposure_inr"], 2)
    assert all(r["cover_gap_packs"] == 0 for r in rows if r["cover_flag"] == "NOT_STOCKED")


def test_fact_lookup_batch_expiry():
    from agent import data as D
    from agent.rules import stock_facts, describe_stock_facts
    f = stock_facts("D2500228")
    assert f["found"] and f["batch"]["expiry_date"] == D.batches()["D2500228"]["expiry_date"]
    assert D.batches()["D2500228"]["expiry_date"] in describe_stock_facts(f)
    assert stock_facts("ZZ999")["found"] is False


def test_fact_lookup_sku_only():
    from agent.rules import stock_facts, describe_stock_facts
    f = stock_facts(None, "PFL1201")
    assert f["found"] and f["sku"]["sku_code"] == "PFL1201" and "batch" not in f
    assert "PFL1201" in describe_stock_facts(f)


def test_parse_expiry_formats():
    from datetime import date
    from agent.rules import parse_expiry
    for s in ["2026-08-31", "2026-08", "08/2026", "8-2026", "Aug 2026", "August 2026", "Aug-26", "2026-08-31T00:00:00"]:
        assert parse_expiry(s) == date(2026, 8, 31), s
    assert parse_expiry("next year") is None and parse_expiry("") is None


def test_claimed_expiry_is_compared_for_email_style_values():
    from agent import data as D
    from agent.rules import check_batch
    real = D.d(D.batches()["J2420408"]["expiry_date"])
    ok, _ = check_batch(None, "J2420408", f"{real:%b %Y}")
    assert ok["check"] == "expiry_match" and ok["result"] == "PASS" and "matches" in ok["detail"]
    bad, _ = check_batch(None, "J2420408", "Jan 2030")
    assert bad["result"] == "WARN"
    none, _ = check_batch(None, "J2420408", None)
    assert none["result"] == "PASS" and "No expiry stated" in none["detail"]
    unreadable, _ = check_batch(None, "J2420408", "soon")
    assert unreadable["result"] == "WARN"


def test_dashboard_stats_and_records_agree():
    from agent.rules import dashboard_records, dashboard_stats
    s = dashboard_stats()
    c = s["claims"]
    assert c["pending"] == len(dashboard_records("pending")["rows"])
    assert c["no_invoice"] == len(dashboard_records("pending_no_invoice")["rows"])
    assert all(not r["invoice_ref"] for r in dashboard_records("pending_no_invoice")["rows"])
    assert sum(x["pending"] for x in c["by_cnf"]) == c["pending"]
    e01 = next(x for x in c["by_cnf"] if x["cnf_code"] == "CF-E01")
    assert e01["pending"] == len(dashboard_records("pending_cnf:CF-E01")["rows"])
    for b in s["batch_buckets"]:
        assert b["batches"] == len(dashboard_records("batches:" + b["key"])["rows"])
    assert dashboard_records("nonsense")["found"] is False


def test_token_cost_uses_policy_prices():
    from agent.usage import cost_usd
    assert cost_usd(1_000_000, 0) == 0.15 and cost_usd(0, 1_000_000) == 0.60
    assert cost_usd(1840, 210) == round((1840 * 0.15 + 210 * 0.60) / 1e6, 6)
