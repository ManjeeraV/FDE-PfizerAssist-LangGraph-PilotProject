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


def test_fefo_breaches_concentrated_at_kolkata():
    assert {v["cnf_code"] for v in R.fefo_violations()} == {"CF-E01"}


def test_allocation_excess_against_two_month_ceiling():
    a = R.allocation_excess("CF-E01", "PFL1201")
    assert a["excess_packs"] == max(0, round(a["on_hand_packs"] - a["ceiling_packs_2_months"]))
    assert R.evaluate_stock("allocation_excess", a)["risk"] == "HIGH"
