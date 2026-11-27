"""Business rules in plain Python. Each function is deterministic and unit-tested.

The model never decides an outcome: it only explains the result these functions return.
"""
from collections import defaultdict
from datetime import date, timedelta

from agent import data as D
from agent import policy as P

PASS, FAIL, GAP = "PASS", "FAIL", "GAP"


def _chk(name, result, detail, ref):
    return {"check": name, "result": result, "detail": detail, "ref": ref}


# ============================== CLAIMS ==============================

def check_window(claim_type: str, claim_date: date, expiry: date | None, invoice_date: date | None) -> dict:
    ref = "CO-POL-014 5.2"
    if claim_type in ("Near expiry", "Expired"):
        if expiry is None:
            return _chk("claim_window", GAP, "Expiry date unknown", ref)
        if claim_date > expiry + timedelta(days=P.EXPIRED_WINDOW_DAYS):
            return _chk("claim_window", FAIL, f"Claim dated {claim_date} is more than 90 days after expiry {expiry}; never accepted", ref)
        if claim_type == "Near expiry":
            start = expiry - timedelta(days=P.NEAR_EXPIRY_WINDOW_DAYS)
            if start <= claim_date <= expiry:
                return _chk("claim_window", PASS, f"{claim_date} within near-expiry window {start}..{expiry}", ref)
            if claim_date > expiry:
                return _chk("claim_window", FAIL, f"Filed as Near expiry but claim date {claim_date} is after expiry {expiry} (should be Expired)", ref)
            return _chk("claim_window", FAIL, f"{claim_date} is before the near-expiry window opens on {start}", ref)
        if expiry <= claim_date:
            return _chk("claim_window", PASS, f"{claim_date} within expired window {expiry}..{expiry + timedelta(days=90)}", ref)
        return _chk("claim_window", FAIL, f"Filed as Expired but batch expires {expiry}, after claim date {claim_date}", ref)
    if claim_type in ("Breakage in transit", "Short supply"):
        if invoice_date is None:
            return _chk("claim_window", GAP, "No invoice date to test the 7-day window", ref)
        if 0 <= (claim_date - invoice_date).days <= P.TRANSIT_WINDOW_DAYS:
            return _chk("claim_window", PASS, f"Claimed {(claim_date - invoice_date).days} days after invoice {invoice_date}", ref)
        return _chk("claim_window", FAIL, f"Claimed {(claim_date - invoice_date).days} days after invoice {invoice_date}; limit 7", ref)
    return _chk("claim_window", GAP, f"Unknown claim type '{claim_type}'", ref)


def check_batch(sku_code: str, batch_no: str, expiry_claimed: date | None) -> tuple[dict, dict | None]:
    b = D.batches().get(D.norm(batch_no))
    if not b:
        return _chk("batch_exists", FAIL, f"Batch {batch_no} not in batch master", "batch_master.csv"), None
    if sku_code and b["sku_code"] != D.norm(sku_code):
        return _chk("sku_batch_match", FAIL, f"Batch {batch_no} belongs to {b['sku_code']}, not {sku_code}", "batch_master.csv"), b
    real = D.d(b["expiry_date"])
    if expiry_claimed and real and (expiry_claimed.year, expiry_claimed.month) != (real.year, real.month):
        return _chk("expiry_match", FAIL, f"Claimed expiry {expiry_claimed} vs batch master {real}", "batch_master.csv"), b
    return _chk("sku_batch_expiry_match", PASS, f"Batch {batch_no} = {b['sku_code']}, expiry {real}", "batch_master.csv"), b


def check_invoice(invoice_ref: str, stockist: str, batch_no: str) -> tuple[dict, date | None]:
    ref = "CO-POL-014 5.3/5.4"
    if not invoice_ref:
        return _chk("invoice_evidence", GAP, "No invoice reference: purchase-ledger verification needs written Area Manager approval (5.4)", ref), None
    lines = D.sales_by_invoice().get(D.norm(invoice_ref), [])
    if not lines:
        return _chk("invoice_evidence", FAIL, f"Invoice {invoice_ref} not found in primary sales", ref), None
    inv_date = D.d(lines[0]["invoice_date"])
    if lines[0]["stockist_code"] != D.norm(stockist):
        return _chk("invoice_evidence", FAIL, f"Invoice {invoice_ref} was billed to {lines[0]['stockist_code']}, not {stockist}", ref), inv_date
    if not any(l["batch_no"] == D.norm(batch_no) for l in lines):
        return _chk("invoice_evidence", FAIL, f"Batch {batch_no} not supplied on invoice {invoice_ref}", ref), inv_date
    return _chk("invoice_evidence", PASS, f"Invoice {invoice_ref} dated {inv_date} supplied batch {batch_no} to {stockist}", ref), inv_date


def billed_qty(stockist: str, batch_no: str) -> dict:
    rows = D.sales_by_stockist_batch().get((D.norm(stockist), D.norm(batch_no)), [])
    inv = sum(r["invoiced_qty"] for r in rows)
    free = sum(r["free_qty"] for r in rows)
    return {"invoiced": inv, "free": free, "total": inv + free, "invoices": sorted({r["invoice_no"] for r in rows})}


def earlier_claims(stockist: str, batch_no: str, exclude_claim_no: str | None = None, before: date | None = None) -> list[dict]:
    out = []
    for c in D.claims():
        if c["stockist_code"] == D.norm(stockist) and c["batch_no"] == D.norm(batch_no) \
                and D.norm(c["claim_no"]) != D.norm(exclude_claim_no) and c["status"] != "Rejected":
            if before is None or (D.d(c["claim_date"]) and D.d(c["claim_date"]) <= before):
                out.append(c)
    return out


def check_quantity(qty: int, billed: dict, prior: list[dict]) -> dict:
    ref = "CO-POL-014 5.5"
    prior_qty = sum(c["qty_claimed"] for c in prior)
    available = billed["total"] - prior_qty
    detail = f"Claimed {qty}; billed {billed['invoiced']} + free {billed['free']} = {billed['total']}; earlier claims {prior_qty}; headroom {available}"
    if billed["total"] == 0:
        return _chk("quantity_cap", FAIL, f"No packs of this batch were ever invoiced to the stockist. {detail}", ref)
    return _chk("quantity_cap", PASS if qty <= available else FAIL, detail, ref)


def check_value(qty: int, sku_code: str, claimed_value: float | None) -> tuple[dict, float]:
    ref = "CO-POL-014 5.7"
    pts = float(D.skus().get(D.norm(sku_code), {}).get("pts_inr") or 0)
    value = round(qty * pts, 2)
    if claimed_value is None:
        return _chk("pts_valuation", PASS, f"Value at PTS = {qty} x {pts} = INR {value:,.2f}", ref), value
    diff = abs(claimed_value - value) / value * 100 if value else 100
    res = PASS if diff <= P.VALUE_TOLERANCE_PCT else FAIL
    return _chk("pts_valuation", res, f"Claimed INR {claimed_value:,.2f} vs {qty} x PTS {pts} = INR {value:,.2f} ({diff:.1f}% diff)", ref), value


def check_duplicates(prior: list[dict]) -> dict:
    ref = "CO-POL-014 5.6 / SOP 2.6.3"
    if not prior:
        return _chk("duplicate_claim", PASS, "No earlier claim on this stockist and batch", ref)
    lst = "; ".join(f"{c['claim_no']} ({c['claim_date']}, {c['qty_claimed']} packs, {c['status']}, CN {c['credit_note_no'] or '-'})" for c in prior)
    return _chk("duplicate_claim", GAP, f"{len(prior)} earlier claim(s): {lst}", ref)


def cn_status(rec: dict) -> dict:
    """Credit note status and TAT vs the 30-day policy."""
    cd, cn = D.d(rec.get("claim_date")), D.d(rec.get("credit_note_date"))
    out = {"status": rec.get("status"), "credit_note_no": rec.get("credit_note_no") or None,
           "credit_value_inr": rec.get("credit_value_inr") or None}
    if cd and cn:
        out["tat_days"] = (cn - cd).days
        out["within_30_days"] = out["tat_days"] <= P.CN_SETTLEMENT_DAYS
    elif cd:
        out["days_open"] = (D.as_of() - cd).days
        out["overdue"] = out["days_open"] > P.CN_SETTLEMENT_DAYS
    return out


def evaluate_claim(fields: dict) -> dict:
    """Run every check in CO-POL-014 Section 5 on one claim. Returns status, reasons, checks and value."""
    f = dict(fields or {})
    register = None
    if f.get("claim_no"):
        register = D.claims_by_no().get(D.norm(f["claim_no"]))
        if register is None:
            return {"status": "REJECT", "reason_codes": ["CLAIM_NOT_FOUND"], "checks": [
                _chk("claim_exists", FAIL, f"Claim {f['claim_no']} not in the claims register", "expiry_claims.csv")],
                "value_at_pts": None, "escalate_to": None}
        # register values fill the gaps the user did not state
        for k_reg, k in (("stockist_code", "stockist_code"), ("sku_code", "sku_code"), ("batch_no", "batch_no"),
                         ("qty_claimed", "qty_claimed"), ("claim_date", "claim_date"), ("claim_type", "claim_type"),
                         ("expiry_date_as_claimed", "expiry_date_as_claimed"), ("original_invoice_ref", "invoice_ref"),
                         ("claim_value_inr", "claimed_value_inr"), ("cnf_code", "cnf_code")):
            if not f.get(k):
                f[k] = register[k_reg]
    batch = D.batches().get(D.norm(f.get("batch_no")))
    if batch and not f.get("sku_code"):
        f["sku_code"] = batch["sku_code"]
    missing = [k for k in ("stockist_code", "batch_no", "qty_claimed") if not f.get(k)]
    if missing:
        return {"status": "ESCALATE", "reason_codes": ["INSUFFICIENT_DETAILS"], "missing": missing, "claim": f,
                "checks": [_chk("required_fields", GAP, f"Missing: {', '.join(missing)}", "CO-POL-014 5.3")],
                "value_at_pts": None, "escalate_to": P.OWNERS["cnf_verifier"]}
    if D.norm(f["stockist_code"]) not in D.stockists():
        return {"status": "REJECT", "reason_codes": ["STOCKIST_NOT_FOUND"], "claim": f, "value_at_pts": None, "escalate_to": None,
                "checks": [_chk("stockist_exists", FAIL, f"Stockist {f['stockist_code']} not in stockist master", "stockist_master.csv")]}
    claim_date = D.d(f.get("claim_date") or "") or D.as_of()
    qty = int(f["qty_claimed"])
    checks = []
    c_batch, b = check_batch(f.get("sku_code"), f["batch_no"], D.d(f.get("expiry_date_as_claimed") or ""))
    checks.append(c_batch)
    c_inv, inv_date = check_invoice(f.get("invoice_ref"), f["stockist_code"], f["batch_no"])
    checks.append(c_inv)
    expiry = D.d(b["expiry_date"]) if b else None
    ctype = f.get("claim_type") or ("Expired" if expiry and claim_date >= expiry else "Near expiry")
    f["claim_type"] = ctype
    checks.append(check_window(ctype, claim_date, expiry, inv_date))
    billed = billed_qty(f["stockist_code"], f["batch_no"])
    prior = earlier_claims(f["stockist_code"], f["batch_no"], f.get("claim_no"), before=claim_date)
    checks.append(check_quantity(qty, billed, prior))
    c_val, value = check_value(qty, f.get("sku_code") or (b or {}).get("sku_code"), f.get("claimed_value_inr") and float(f["claimed_value_inr"]))
    checks.append(c_val)
    checks.append(check_duplicates(prior))

    codes = [c["check"].upper() + "_" + c["result"] for c in checks if c["result"] != PASS]
    if any(c["result"] == FAIL for c in checks):
        status, owner = "REJECT", None
    elif any(c["result"] == GAP for c in checks):
        status = "ESCALATE"
        owner = P.OWNERS["area_manager"] if c_inv["result"] == GAP else P.OWNERS["claims"]
    else:
        status, owner = "APPROVE", None
    out = {"status": status, "reason_codes": codes or ["ALL_CHECKS_PASSED"], "checks": checks, "claim": f,
           "value_at_pts": value, "billed": billed, "escalate_to": owner}
    if register:
        out["register"] = cn_status(register)
    return out


# ============================== STOCK ==============================

def _batch_life(batch_no: str, expiry: date, as_of: date) -> dict:
    b = D.batches().get(D.norm(batch_no), {})
    mfg = D.d(b.get("mfg_date", ""))
    days_left = (expiry - as_of).days
    if mfg:
        total = (expiry - mfg).days
    else:
        sku = D.skus().get(b.get("sku_code", ""), {})
        total = int(float(sku.get("shelf_life_months") or 24) * P.DAYS_PER_MONTH)
    return {"days_to_expiry": days_left, "rsl_pct": round(100 * days_left / total, 1) if total else None}


def _pts(sku):
    return float(D.skus().get(D.norm(sku), {}).get("pts_inr") or 0)


def project_at_risk(rows: list[dict], as_of: date) -> list[dict]:
    """FEFO projection per CFA+SKU: outward consumes the earliest-expiry batch first; what cannot be sold
    before it hits the 60-day block is at risk, valued at PTS."""
    groups = defaultdict(list)
    for r in rows:
        if r["batch_no"] and r["qty_on_hand_packs"] > 0:
            groups[(D.norm(r["cnf_code"]), r["sku_code"])].append(r)
    out = []
    for (cnf, sku), lst in groups.items():
        lst.sort(key=lambda r: r["expiry_date"])
        outward = lst[0]["avg_monthly_outward_packs"]
        sold_before = 0.0
        for r in lst:
            exp = D.d(r["expiry_date"])
            life = _batch_life(r["batch_no"], exp, as_of)
            sell_months = max(0.0, (life["days_to_expiry"] - P.MIN_DAYS_TO_EXPIRY_DISPATCH) / P.DAYS_PER_MONTH)
            capacity = max(0.0, outward * sell_months - sold_before)
            sellable = min(r["qty_on_hand_packs"], capacity)
            sold_before += sellable
            at_risk = int(round(r["qty_on_hand_packs"] - sellable))
            out.append({"cnf_code": cnf, "cnf_city": r["cnf_city"], "sku_code": sku, "batch_no": r["batch_no"],
                        "expiry_date": r["expiry_date"], "qty_on_hand_packs": r["qty_on_hand_packs"],
                        "avg_monthly_outward_packs": outward, **life,
                        "blocked_lt_60d": life["days_to_expiry"] < P.MIN_DAYS_TO_EXPIRY_DISPATCH,
                        "below_60pct_rsl": life["rsl_pct"] is not None and life["rsl_pct"] < P.MIN_RSL_PCT_AT_DISPATCH,
                        "projected_at_risk_packs": at_risk, "pts_inr": _pts(sku),
                        "exposure_inr": round(at_risk * _pts(sku), 2)})
    return out


def batches_below_rsl(cnf: str | None = None, sku: str | None = None) -> list[dict]:
    """Use case 1: batches below 60% remaining shelf life (CO-POL-014 7.1)."""
    return [r for r in project_at_risk(D.latest_snapshot(cnf, sku), D.as_of()) if r["below_60pct_rsl"]]


def batches_expiring_within(days: int = P.MIN_DAYS_TO_EXPIRY_DISPATCH, cnf: str | None = None, sku: str | None = None) -> list[dict]:
    """Use case 4: stock with less than 60 days to expiry (blocked, CO-POL-014 7.2)."""
    return [r for r in project_at_risk(D.latest_snapshot(cnf, sku), D.as_of()) if r["days_to_expiry"] < days]


def cover_flag(qty: int, outward: float) -> tuple[str, float | None]:
    if qty <= 0:
        return "STOCKOUT", 0.0
    if outward <= 0:
        return "NO_MOVEMENT", None
    cover = round(qty / outward, 2)
    if cover < P.LOW_COVER_MONTHS:
        return "LOW_COVER", cover
    if cover > P.TOPUP_MONTHS:
        return "HIGH_COVER", cover
    return "NORMAL", cover


def stock_position(cnf: str | None = None, sku: str | None = None) -> list[dict]:
    """Per CFA+SKU stock cover with stockout / low / high flags and expiry exposure."""
    rows = D.latest_snapshot(cnf, sku)
    risk = project_at_risk(rows, D.as_of())
    agg = defaultdict(lambda: {"qty": 0, "outward": 0.0, "exposure": 0.0, "at_risk": 0, "city": ""})
    for r in rows:
        a = agg[(D.norm(r["cnf_code"]), r["sku_code"])]
        a["qty"] += r["qty_on_hand_packs"]
        a["outward"] = max(a["outward"], r["avg_monthly_outward_packs"])
        a["city"] = r["cnf_city"]
    for r in risk:
        a = agg[(r["cnf_code"], r["sku_code"])]
        a["exposure"] += r["exposure_inr"]
        a["at_risk"] += r["projected_at_risk_packs"]
    out = []
    for (c, s), a in sorted(agg.items()):
        flag, cover = cover_flag(a["qty"], a["outward"])
        out.append({"cnf_code": c, "cnf_city": a["city"], "sku_code": s, "qty_on_hand_packs": a["qty"],
                    "avg_monthly_outward_packs": a["outward"], "cover_months": cover, "cover_flag": flag,
                    "projected_at_risk_packs": a["at_risk"], "exposure_inr": round(a["exposure"], 2)})
    return out


def fefo_violations(cnf: str | None = None, sku: str | None = None, lookback_days: int = P.FEFO_LOOKBACK_DAYS) -> list[dict]:
    """Use case 2: shipments in the last month not picked in FEFO order (SC-AGR-CF-003 6.3).
    A line breaks FEFO when an eligible batch (>=60 days to expiry on the invoice date) with an earlier expiry
    was on hand at that CFA in both the opening and closing snapshots of the period."""
    as_of = D.as_of()
    start = as_of - timedelta(days=lookback_days)
    snaps = sorted({r["snapshot_date"] for r in D.snapshot() if r["snapshot_date"] <= start.isoformat()})
    opening = snaps[-1] if snaps else None
    closing = {(D.norm(r["cnf_code"]), r["batch_no"]) for r in D.latest_snapshot() if r["batch_no"] and r["qty_on_hand_packs"] > 0}
    onhand = defaultdict(list)
    for r in D.snapshot():
        # on hand at the start AND still on hand at the end -> it was available for every pick in the period
        if r["snapshot_date"] == opening and r["batch_no"] and r["qty_on_hand_packs"] > 0 \
                and (D.norm(r["cnf_code"]), r["batch_no"]) in closing:
            onhand[(D.norm(r["cnf_code"]), r["sku_code"])].append(r)
    out = []
    for s in D.sales():
        inv_d = D.d(s["invoice_date"])
        if not s["batch_no"] or not inv_d or not (start < inv_d <= as_of):
            continue
        if cnf and D.norm(s["cnf_code"]) != D.norm(cnf):
            continue
        if sku and s["sku_code"] != D.norm(sku):
            continue
        b = D.batches().get(s["batch_no"])
        if not b:
            continue
        picked = D.d(b["expiry_date"])
        earlier = [r for r in onhand[(D.norm(s["cnf_code"]), s["sku_code"])]
                   if D.d(r["expiry_date"]) < picked and (D.d(r["expiry_date"]) - inv_d).days >= P.MIN_DAYS_TO_EXPIRY_DISPATCH]
        if earlier:
            e = min(earlier, key=lambda r: r["expiry_date"])
            out.append({"invoice_no": s["invoice_no"], "invoice_date": s["invoice_date"], "cnf_code": s["cnf_code"],
                        "sku_code": s["sku_code"], "batch_picked": s["batch_no"], "picked_expiry": b["expiry_date"],
                        "fefo_batch": e["batch_no"], "fefo_expiry": e["expiry_date"],
                        "qty": s["invoiced_qty"] + s["free_qty"]})
    return out


def dispatch_batches(invoice_no: str, sku: str | None = None, cnf: str | None = None) -> dict:
    """Use case 3: FEFO batches to dispatch for an order line, excluding blocked/short-RSL stock."""
    lines = D.sales_by_invoice().get(D.norm(invoice_no), [])
    if not lines:
        return {"found": False, "reason": f"Invoice {invoice_no} not found"}
    if sku:
        lines = [l for l in lines if l["sku_code"] == D.norm(sku)]
        if not lines:
            return {"found": False, "reason": f"SKU {sku} not on invoice {invoice_no}"}
    if cnf and D.norm(lines[0]["cnf_code"]) != D.norm(cnf):
        return {"found": False, "reason": f"Invoice {invoice_no} was billed by {lines[0]['cnf_code']}, not {cnf}"}
    as_of = D.as_of()
    plans = []
    for s in sorted({l["sku_code"] for l in lines}):
        sl = [l for l in lines if l["sku_code"] == s]
        need = max(l["ordered_qty"] for l in sl) or sum(l["invoiced_qty"] for l in sl)
        stock = sorted((r for r in D.latest_snapshot(lines[0]["cnf_code"], s) if r["batch_no"] and r["qty_on_hand_packs"] > 0),
                       key=lambda r: r["expiry_date"])
        picks, excluded, left = [], [], need
        for r in stock:
            life = _batch_life(r["batch_no"], D.d(r["expiry_date"]), as_of)
            if life["days_to_expiry"] < P.MIN_DAYS_TO_EXPIRY_DISPATCH or (life["rsl_pct"] or 0) < P.MIN_RSL_PCT_AT_DISPATCH:
                excluded.append({"batch_no": r["batch_no"], "expiry_date": r["expiry_date"], **life})
                continue
            if left <= 0:
                break
            take = min(left, r["qty_on_hand_packs"])
            picks.append({"batch_no": r["batch_no"], "expiry_date": r["expiry_date"], "qty": take, **life})
            left -= take
        plans.append({"sku_code": s, "required_packs": need, "picks": picks, "short_packs": max(0, left),
                      "excluded_batches": excluded, "invoiced_batches": [l["batch_no"] for l in sl]})
    return {"found": True, "invoice_no": invoice_no, "cnf_code": lines[0]["cnf_code"], "stockist_code": lines[0]["stockist_code"],
            "as_of": as_of.isoformat(), "lines": plans}


def allocation_share(cnf: str, sku: str, months: int = 3) -> dict:
    """Derived share: this CFA's primary sales of the SKU / national, last `months` months (proxy for planning workbook)."""
    start = D.as_of() - timedelta(days=int(months * P.DAYS_PER_MONTH))
    tot, mine = 0, 0
    for s in D.sales():
        if s["sku_code"] == D.norm(sku) and D.d(s["invoice_date"]) and D.d(s["invoice_date"]) > start:
            q = s["invoiced_qty"] + s["free_qty"]
            tot += q
            if D.norm(s["cnf_code"]) == D.norm(cnf):
                mine += q
    return {"cnf_code": cnf, "sku_code": sku, "share_pct": round(100 * mine / tot, 1) if tot else None,
            "cnf_packs": mine, "national_packs": tot, "months": months, "derived": True}


def allocation_excess(cnf: str, sku: str) -> dict:
    """Use case 5: is stock at the CFA above the SOP 2.2 ceiling of 2 months of allocated volume?"""
    share = allocation_share(cnf, sku)
    snap = D.latest_snapshot(sku_code=sku)
    by_cnf = defaultdict(lambda: [0, 0.0])
    for r in snap:
        by_cnf[D.norm(r["cnf_code"])][0] += r["qty_on_hand_packs"]
        by_cnf[D.norm(r["cnf_code"])][1] = max(by_cnf[D.norm(r["cnf_code"])][1], r["avg_monthly_outward_packs"])
    national_outward = sum(v[1] for v in by_cnf.values())
    on_hand, own_outward = by_cnf.get(D.norm(cnf), [0, 0.0])
    alloc_monthly = round(national_outward * (share["share_pct"] or 0) / 100, 1)
    ceiling = round(alloc_monthly * P.TOPUP_MONTHS, 1)
    excess = max(0, int(round(on_hand - ceiling)))
    return {**share, "on_hand_packs": on_hand, "cnf_avg_monthly_outward": own_outward,
            "national_avg_monthly_outward": national_outward, "allocated_monthly_packs": alloc_monthly,
            "ceiling_packs_2_months": ceiling, "excess_packs": excess, "excess_value_inr": round(excess * _pts(sku), 2),
            "cover_months": round(on_hand / own_outward, 2) if own_outward else None,
            "short_elsewhere": sorted(c for c, (q, o) in by_cnf.items() if o and q / o < P.LOW_COVER_MONTHS)}


def evaluate_stock(intent: str, findings: dict) -> dict:
    """Turn computed findings into risk band, value at PTS, reason codes and owner."""
    codes, value, owner = [], 0.0, None
    rows = findings.get("rows") or []
    if intent in ("shelf_life_lt_60pct", "expiry_lt_60d", "stock_position"):
        value = sum(r.get("exposure_inr", 0) for r in rows)
        if any(r.get("blocked_lt_60d") for r in rows):
            codes.append("BLOCKED_LT_60D_TO_EXPIRY")
        if any(r.get("below_60pct_rsl") for r in rows):
            codes.append("RSL_BELOW_60PCT")
        for f in ("STOCKOUT", "LOW_COVER", "HIGH_COVER"):
            if any(r.get("cover_flag") == f for r in rows):
                codes.append(f)
        if value > 0:
            codes.append("PROJECTED_EXPIRY_EXPOSURE")
        owner = P.OWNERS["supply_chain"]
    elif intent == "fefo_violation":
        if rows:
            codes.append("FEFO_BREACH")
            value = sum(r["qty"] * _pts(r["sku_code"]) for r in rows)
        owner = P.OWNERS["supply_chain"]
    elif intent == "dispatch_batches":
        for l in findings.get("lines", []):
            if l["short_packs"]:
                codes.append("SHORT_SUPPLY")
            if l["excluded_batches"]:
                codes.append("BATCHES_EXCLUDED_RSL")
            if set(l["invoiced_batches"]) - {p["batch_no"] for p in l["picks"]}:
                codes.append("INVOICED_BATCH_DIFFERS_FROM_FEFO")
        owner = P.OWNERS["supply_chain"]
    elif intent == "allocation_excess":
        value = findings.get("excess_value_inr", 0)
        if findings.get("excess_packs"):
            codes.append("EXCESS_OVER_2M_ALLOCATION")
        if findings.get("short_elsewhere"):
            codes.append("SHORT_AT_OTHER_CFAS")
        owner = P.OWNERS["allocation"]
    if findings.get("found") is False or (not rows and intent in ("shelf_life_lt_60pct", "expiry_lt_60d", "stock_position") and findings.get("error")):
        return {"risk": "UNKNOWN", "value_inr": 0, "reason_codes": ["NOT_FOUND"], "escalate": False, "owner": None}
    if "BLOCKED_LT_60D_TO_EXPIRY" in codes or value >= P.HIGH_RISK_EXPOSURE_INR or "EXCESS_OVER_2M_ALLOCATION" in codes:
        risk = "HIGH"
    elif codes:
        risk = "MEDIUM"
    else:
        risk = "LOW"
    escalate = risk == "HIGH" or "FEFO_BREACH" in codes
    if escalate and any(c in ("CF-E01",) for c in {r.get("cnf_code") for r in rows} | {findings.get("cnf_code")}):
        owner = P.OWNERS["east_rdm"] + " / " + owner
    return {"risk": risk, "value_inr": round(value, 2), "reason_codes": codes or ["NO_ISSUES"], "escalate": escalate, "owner": owner}
