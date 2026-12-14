"""Business rules in plain Python. Each function is deterministic and unit-tested.

The model never decides an outcome: it only explains the result these functions return.
"""
from collections import defaultdict
from datetime import date, timedelta

from agent import data as D
from agent import policy as P

PASS, FAIL, GAP, WARN = "PASS", "FAIL", "GAP", "WARN"  # WARN is shown to the user but does not change the status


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


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_expiry(value) -> date | None:
    """Claimed expiry as written by a stockist or the model: 2026-08-31, 2026-08, 08/2026, 8-2026, Aug 2026,
    August 2026, Sep-26, 2026-09-30T00:00:00. Month-only values become the last day of that month."""
    import calendar
    import re
    if isinstance(value, date):
        return value
    s = str(value or "").strip().lower()
    if not s:
        return None
    full = D.d(s[:10])
    if full:
        return full
    y = m = None
    if (x := re.fullmatch(r"(\d{4})[-/.](\d{1,2})", s)):
        y, m = int(x[1]), int(x[2])
    elif (x := re.fullmatch(r"(\d{1,2})[-/.\s](\d{4}|\d{2})", s)):
        m, y = int(x[1]), int(x[2])
    elif (x := re.fullmatch(r"([a-z]{3})[a-z]*\.?[-\s,']*(\d{4}|\d{2})", s)) and x[1] in _MONTHS:
        m, y = _MONTHS[x[1]], int(x[2])
    if not (y and m and 1 <= m <= 12):
        return None
    y = y + 2000 if y < 100 else y
    return date(y, m, calendar.monthrange(y, m)[1])


def check_batch(sku_code: str, batch_no: str, expiry_claimed) -> tuple[dict, dict | None]:
    """Batch exists, and the claimed expiry is compared with the batch-master expiry (month and year)."""
    b = D.batches().get(D.norm(batch_no))
    if not b:
        return _chk("batch_exists", FAIL, f"Batch {batch_no} not in batch master", "batch_master.csv"), None
    # The batch number is authoritative: its SKU comes from batch_master, so product shorthand
    # in the claim ("Amlo 5", "Amox-Clav 625") is not compared with the SKU description.
    real = D.d(b["expiry_date"])
    raw = "" if expiry_claimed is None else str(expiry_claimed).strip()
    claimed = parse_expiry(expiry_claimed)
    ref = "batch_master.csv"
    if not raw:
        return _chk("expiry_match", PASS, f"No expiry stated in the claim; batch {batch_no} ({b['sku_code']}) expires "
                    f"{real} per batch master, used for validation", ref), b
    if not claimed:
        return _chk("expiry_match", WARN, f"Claimed expiry '{raw}' could not be read; batch-master expiry {real} "
                    "is used for validation", ref), b
    if real and (claimed.year, claimed.month) != (real.year, real.month):
        # the batch is authoritative: validate on the batch-master expiry and warn about the claimed one
        return _chk("expiry_match", WARN, f"Claimed expiry {claimed:%b %Y} does not match batch {batch_no} expiry "
                    f"{real}; the batch-master expiry is used for validation", ref), b
    return _chk("expiry_match", PASS, f"Claimed expiry {claimed:%b %Y} matches batch {batch_no} ({b['sku_code']}) "
                f"expiry {real} in batch master", ref), b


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
    out = {"status": rec.get("status"), "credit_note_no": rec.get("credit_note_no") or "not issued yet",
           "credit_value_inr": rec.get("credit_value_inr") or "not issued yet"}
    if cd and cn:
        out["tat_days"] = (cn - cd).days
        out["within_30_days"] = out["tat_days"] <= P.CN_SETTLEMENT_DAYS
    elif cd:
        out["days_open"] = (D.as_of() - cd).days
        out["overdue"] = out["days_open"] > P.CN_SETTLEMENT_DAYS
    return out


def sku_label(sku: str) -> str:
    """'PFL1002 (Amoxicillin 500 mg + Clavulanic acid 125 mg tablets)' when the code is known."""
    s = D.skus().get(D.norm(sku or ""))
    return f"{s['sku_code']} ({s['product_description']})" if s else (sku or "")


def stockist_from_invoice(invoice_ref: str) -> str | None:
    """The stockist billed on this invoice, only if the invoice resolves to exactly one stockist."""
    found = {r["stockist_code"] for r in D.sales_by_invoice().get(D.norm(invoice_ref), [])}
    return found.pop() if len(found) == 1 else None


def batch_from_invoice(invoice_ref: str, stockist_code: str | None, product: str | None) -> tuple[str | None, list]:
    """Find the batch when the claim gives no batch number.
    One batch on the invoice -> use it. Several -> keep those whose SKU code or full description matches
    the product as written; if still not exactly one, return the options so the user can be asked."""
    lines = [r for r in D.sales_by_invoice().get(D.norm(invoice_ref), [])
             if not stockist_code or r["stockist_code"] == D.norm(stockist_code)]
    opts = list({r["batch_no"]: {"batch_no": r["batch_no"], "sku_code": r["sku_code"]} for r in lines}.values())
    if len(opts) == 1:
        return opts[0]["batch_no"], opts
    p = (product or "").strip().lower()
    if p:
        hit = [o for o in opts if p == o["sku_code"].lower()
               or p == D.skus().get(o["sku_code"], {}).get("product_description", "").lower()]
        if len(hit) == 1:
            return hit[0]["batch_no"], opts
    return None, opts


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
        # a registered claim was lodged on its register date: that wins over an email received_date or a typed date
        if register.get("claim_date"):
            f["claim_date"] = register["claim_date"]
    notes = []
    if not f.get("stockist_code") and f.get("invoice_ref"):
        found = stockist_from_invoice(f["invoice_ref"])
        if found:
            f["stockist_code"] = found
            notes.append(_chk("stockist_identified", PASS, f"Stockist {found} taken from invoice {f['invoice_ref']}", "primary_sales.csv"))
    options = []
    if not f.get("batch_no") and f.get("invoice_ref"):
        found, options = batch_from_invoice(f["invoice_ref"], f.get("stockist_code"), f.get("sku_code") or f.get("product"))
        if found:
            f["batch_no"] = found
    batch = D.batches().get(D.norm(f.get("batch_no")))
    if batch:  # batch is authoritative: take the SKU from batch_master, ignore product shorthand
        if f.get("sku_code") and D.norm(f["sku_code"]) != batch["sku_code"]:
            f["product_as_written"] = f["sku_code"]
        f["sku_code"] = batch["sku_code"]

    # every missing input is asked for together; no defaults (the claim window depends on claim_date)
    missing = [k for k in ("stockist_code", "batch_no", "qty_claimed", "claim_date") if not f.get(k)]
    if f.get("claim_date") and not D.d(f["claim_date"]):
        missing.append("claim_date")
    # no invoice, or an invoice number not in primary sales: §5.4 needs Area Manager purchase-ledger evidence -> escalate
    inv_ok = bool(f.get("invoice_ref")) and bool(D.sales_by_invoice().get(D.norm(f["invoice_ref"])))
    if not inv_ok:
        code = "INVOICE_INVALID" if f.get("invoice_ref") else "INVOICE_MISSING"
        what = (f"Invoice {f['invoice_ref']} is not in primary sales" if f.get("invoice_ref")
                else "No invoice reference given")
        also = f" Also missing: {', '.join(m.replace('_', ' ') for m in missing)}." if missing else ""
        return {"status": "ESCALATE", "reason_codes": [code] + ["MISSING_" + m.upper() for m in missing],
                "missing": missing, "claim": f, "value_at_pts": None, "escalate_to": P.OWNERS["area_manager"],
                "checks": notes + [_chk("invoice_evidence", GAP, f"{what}; the purchase must be verified against the "
                                        "stockist's purchase ledger and approved by the Area Manager." + also,
                                        "CO-POL-014 5.4, primary_sales.csv")]}
    if missing:
        ask =", ".join(m.replace("_", " ").replace("qty", "quantity") for m in missing)
        detail = f"Please provide {ask}."
        if "batch_no" in missing and len(options) > 1:
            detail += (f" Invoice {f['invoice_ref']} has {len(options)} batches: "
                       + "; ".join(f"{o['batch_no']} = {sku_label(o['sku_code'])}" for o in options))
        return {"status": "NEED_INFO", "reason_codes": ["MISSING_" + m.upper() for m in missing], "missing": missing,
                "batch_options": options, "claim": f, "value_at_pts": None, "escalate_to": None,
                "checks": notes + [_chk("required_fields", GAP, detail, "CO-POL-014 5.3")]}
    if D.norm(f["stockist_code"]) not in D.stockists():
        return {"status": "REJECT", "reason_codes": ["STOCKIST_NOT_FOUND"], "claim": f, "value_at_pts": None, "escalate_to": None,
                "checks": [_chk("stockist_exists", FAIL, f"Stockist {f['stockist_code']} not in stockist master", "stockist_master.csv")]}
    claim_date = D.d(f["claim_date"])
    qty = int(f["qty_claimed"])
    checks = []
    c_batch, b = check_batch(f.get("sku_code"), f["batch_no"], f.get("expiry_date_as_claimed"))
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
    c_val, value = check_value(qty, f.get("sku_code") or (b or {}).get("sku_code"), float(f["claimed_value_inr"]) if f.get("claimed_value_inr") not in (None, "") else None)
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


def evaluate_claims(lines: list[dict]) -> dict:
    """Multi-line claim (e.g. one email listing several batches): evaluate_claim on each line, then summarise.
    Overall: ESCALATE if any line needs a named owner, else NEED_INFO if any line lacks input,
    else APPROVE / REJECT when all lines agree, else PARTIAL (some approve, some reject)."""
    results = []
    for i, line in enumerate(lines, 1):
        v = evaluate_claim(line)
        v["line"] = i
        results.append(v)
    st = [v["status"] for v in results]
    if "ESCALATE" in st:
        status = "ESCALATE"
    elif "NEED_INFO" in st:
        status = "NEED_INFO"
    elif all(s == "APPROVE" for s in st):
        status = "APPROVE"
    elif all(s == "REJECT" for s in st):
        status = "REJECT"
    else:
        status = "PARTIAL"
    owners = [v["escalate_to"] for v in results if v["status"] == "ESCALATE" and v.get("escalate_to")]
    checks, rows, codes, missing = [], [], [], []
    for v in results:
        c = v.get("claim") or {}
        tag = f"L{v['line']} {c.get('batch_no') or c.get('product') or ''}".strip()
        checks += [{**k, "check": f"{tag}: {k['check']}"} for k in v["checks"]]
        codes += [f"L{v['line']}_{r}" for r in v["reason_codes"]]
        missing += [f"line {v['line']} {m}" for m in v.get("missing", [])]
        rows.append({"line": v["line"], "product": c.get("product_as_written") or c.get("product"),
                     "sku": sku_label(c.get("sku_code")) if c.get("sku_code") else None, "batch_no": c.get("batch_no"),
                     "qty_claimed": c.get("qty_claimed"), "invoice_ref": c.get("invoice_ref"), "status": v["status"],
                     "value_at_pts": v.get("value_at_pts"),
                     "issues": "; ".join(k["detail"] for k in v["checks"] if k["result"] != PASS) or "All checks passed"})
    approved = round(sum(v["value_at_pts"] or 0 for v in results if v["status"] == "APPROVE"), 2)
    return {"status": status, "reason_codes": codes, "checks": checks, "rows": rows, "line_results": results,
            "summary": {s: st.count(s) for s in dict.fromkeys(st)}, "value_at_pts": approved,
            "total_claimed_at_pts": round(sum(v["value_at_pts"] or 0 for v in results), 2),
            "missing": missing, "escalate_to": "; ".join(dict.fromkeys(owners)) or None}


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


def stock_facts(batch_no: str | None = None, sku: str | None = None, cnf: str | None = None) -> dict:
    """fact_lookup: plain facts about a batch or SKU from batch_master, sku_master and the latest snapshot. No risk."""
    as_of = D.as_of()
    out = {"as_of": as_of.isoformat()}
    if batch_no:
        b = D.batches().get(D.norm(batch_no))
        if not b:
            return {"found": False, "error": f"Batch {batch_no} is not in the batch master"}
        sku = b["sku_code"]
        exp = D.d(b["expiry_date"])
        out["batch"] = {"batch_no": b["batch_no"], "sku_code": sku, "mfg_site": b["mfg_site"], "mfg_date": b["mfg_date"],
                        "expiry_date": b["expiry_date"], "batch_qty_packs": b["batch_qty_packs"],
                        **_batch_life(b["batch_no"], exp, as_of)}
    if sku:
        s = D.skus().get(D.norm(sku))
        if not s:
            return {"found": False, "error": f"SKU {sku} is not in the SKU master"}
        out["sku"] = {k: s[k] for k in ("sku_code", "product_description", "pack", "therapy_area", "shelf_life_months",
                                         "storage", "pts_inr", "mrp_inr") if k in s}
        snap = [r for r in D.latest_snapshot(cnf, s["sku_code"]) if r["qty_on_hand_packs"] > 0
                and (not batch_no or r["batch_no"] == D.norm(batch_no))]
        out["stock"] = [{"cnf_code": r["cnf_code"], "cnf_city": r["cnf_city"], "batch_no": r["batch_no"],
                         "expiry_date": r["expiry_date"], "qty_on_hand_packs": r["qty_on_hand_packs"]} for r in snap]
        out["snapshot_date"] = D.latest_snapshot_date()
    if not (batch_no or sku):
        return {"found": False, "error": "Give a batch number or SKU code to look up"}
    out["found"] = True
    return out


def describe_stock_facts(f: dict) -> str:
    """Plain-language answer built in code (exact values, no model)."""
    if not f.get("found"):
        return f.get("error", "Not found.")
    lines = []
    s, b = f.get("sku") or {}, f.get("batch")
    if b:
        lines.append(f"**Batch {b['batch_no']}** is {s.get('sku_code')} ({s.get('product_description')}).")
        lines.append(f"- **Expiry date:** {b['expiry_date']} ({b['days_to_expiry']} days from {f['as_of']}; "
                     f"{b['rsl_pct']}% of shelf life remaining)")
        lines.append(f"- **Manufactured:** {b['mfg_date']} at {b['mfg_site']}; batch size {int(float(b['batch_qty_packs'] or 0)):,} packs")
    elif s:
        lines.append(f"**{s['sku_code']}** is {s.get('product_description')} ({s.get('pack')}).")
    if s:
        lines.append(f"- **Shelf life:** {s.get('shelf_life_months')} months · **PTS:** INR {s.get('pts_inr')} · "
                     f"**MRP:** INR {s.get('mrp_inr')} · {s.get('therapy_area')}")
    stock = f.get("stock") or []
    if stock:
        tot = sum(r["qty_on_hand_packs"] for r in stock)
        by_cnf = defaultdict(lambda: [0, "", 0])  # packs, city, batches
        for r in stock:
            a = by_cnf[r["cnf_code"]]
            a[0] += r["qty_on_hand_packs"]; a[1] = r["cnf_city"]; a[2] += 1
        lines.append(f"- **Stock on hand ({f['snapshot_date']}):** {tot:,} packs")
        lines += [f"  - {c} {city}: {q:,} packs" + (f" in {n} batches" if n > 1 else "")
                  for c, (q, city, n) in sorted(by_cnf.items())]
    elif s:
        lines.append(f"- **Stock on hand ({f.get('snapshot_date')}):** none at the C&F agents")
    return "\n".join(lines)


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
    if qty <= 0 and outward <= 0:
        return "NOT_STOCKED", None  # no stock and no demand: the SKU is not sold at this CFA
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
        # packs needed to reach 1 month of cover: the sales at risk from a stockout / low cover
        gap = int(round(max(0.0, a["outward"] * P.LOW_COVER_MONTHS - a["qty"]))) if flag in ("STOCKOUT", "LOW_COVER") else 0
        out.append({"cnf_code": c, "cnf_city": a["city"], "sku_code": s, "qty_on_hand_packs": a["qty"],
                    "avg_monthly_outward_packs": a["outward"], "cover_months": cover, "cover_flag": flag,
                    "cover_gap_packs": gap, "cover_gap_inr": round(gap * _pts(s), 2),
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
        invoiced = sum(l["invoiced_qty"] for l in sl)
        stock = sorted((r for r in D.latest_snapshot(lines[0]["cnf_code"], s) if r["batch_no"] and r["qty_on_hand_packs"] > 0),
                       key=lambda r: r["expiry_date"])
        # batches already invoiced on this order are the dispatch; only the outstanding qty is planned from stock
        picks, invoiced_below_rsl = [], []
        for l in sl:
            if l["batch_no"] and l["invoiced_qty"] > 0:
                exp = (D.batches().get(l["batch_no"]) or {}).get("expiry_date", "")
                life = _batch_life(l["batch_no"], D.d(exp), as_of) if exp else {}
                picks.append({"batch_no": l["batch_no"], "expiry_date": exp, "qty": l["invoiced_qty"], "source": "invoiced", **life})
                if life and (life["days_to_expiry"] < P.MIN_DAYS_TO_EXPIRY_DISPATCH or (life["rsl_pct"] or 0) < P.MIN_RSL_PCT_AT_DISPATCH):
                    invoiced_below_rsl.append(l["batch_no"])
        excluded, left = [], max(0, need - invoiced)
        eligible, available = [], []  # available: every on-hand batch at the CFA, FEFO order, with its allocation
        for r in stock:
            life = _batch_life(r["batch_no"], D.d(r["expiry_date"]), as_of)
            row = {"cnf_code": lines[0]["cnf_code"], "batch_no": r["batch_no"], "expiry_date": r["expiry_date"],
                   "on_hand_packs": r["qty_on_hand_packs"], **life}
            if life["days_to_expiry"] < P.MIN_DAYS_TO_EXPIRY_DISPATCH or (life["rsl_pct"] or 0) < P.MIN_RSL_PCT_AT_DISPATCH:
                excluded.append({"batch_no": r["batch_no"], "expiry_date": r["expiry_date"], **life})
                available.append({**row, "allocate_packs": 0, "status": "EXCLUDED (<60 days or <60% RSL)"})
                continue
            eligible.append(r)
            take = min(left, r["qty_on_hand_packs"]) if left > 0 else 0
            available.append({**row, "allocate_packs": take, "status": "ALLOCATE (FEFO)" if take else "ELIGIBLE, not needed"})
            if not take:
                continue
            picks.append({"batch_no": r["batch_no"], "expiry_date": r["expiry_date"], "qty": take, "source": "stock (FEFO)", **life})
            left -= take
        # billing CFA cannot fill the order: list eligible stock of the SKU at other CFAs (FEFO) as transfer options
        other = []
        if left > 0:
            for r in sorted((r for r in D.latest_snapshot(sku_code=s) if r["batch_no"] and r["qty_on_hand_packs"] > 0
                             and D.norm(r["cnf_code"]) != D.norm(lines[0]["cnf_code"])),
                            key=lambda r: (r["expiry_date"], r["cnf_code"])):
                life = _batch_life(r["batch_no"], D.d(r["expiry_date"]), as_of)
                if life["days_to_expiry"] >= P.MIN_DAYS_TO_EXPIRY_DISPATCH and (life["rsl_pct"] or 0) >= P.MIN_RSL_PCT_AT_DISPATCH:
                    other.append({"cnf_code": r["cnf_code"], "batch_no": r["batch_no"], "expiry_date": r["expiry_date"],
                                  "on_hand_packs": r["qty_on_hand_packs"], **life, "allocate_packs": 0,
                                  "status": "AVAILABLE AT OTHER CFA (transfer)"})
        inv_exp = [p["expiry_date"] for p in picks if p["source"] == "invoiced" and p["expiry_date"]]
        earlier = [r["batch_no"] for r in eligible if inv_exp and r["expiry_date"] < min(inv_exp)
                   and r["batch_no"] not in {l["batch_no"] for l in sl}]
        plans.append({"sku_code": s, "required_packs": need, "invoiced_packs": invoiced, "picks": picks,
                      "short_packs": max(0, left), "excluded_batches": excluded,
                      "available_batches": available, "other_cfa_batches": other,
                      "invoiced_batches": [l["batch_no"] for l in sl], "fefo_earlier_batches": earlier,
                      "invoiced_below_rsl": invoiced_below_rsl})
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
        if intent == "stock_position":  # stockout / low cover: value the sales at risk (gap to 1 month of cover)
            gap = sum(r.get("cover_gap_inr", 0) for r in rows)
            findings["expiry_exposure_inr"] = round(value, 2)
            findings["cover_gap_inr"] = round(gap, 2)
            findings["flag_counts"] = {f: sum(r.get("cover_flag") == f for r in rows)
                                       for f in ("STOCKOUT", "LOW_COVER", "NORMAL", "HIGH_COVER", "NO_MOVEMENT", "NOT_STOCKED")}
            if gap > 0:
                codes.append("SALES_AT_RISK_COVER_GAP")
            value += gap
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
                value += l["short_packs"] * _pts(l["sku_code"])  # unsupplied qty is cancelled (SOP 2.4): lost sale at PTS
            if l["excluded_batches"]:
                codes.append("BATCHES_EXCLUDED_RSL")
            if l.get("fefo_earlier_batches"):  # an eligible earlier-expiry batch was on hand but not invoiced
                codes.append("INVOICED_BATCH_DIFFERS_FROM_FEFO")
            if l.get("invoiced_below_rsl"):
                codes.append("INVOICED_BATCH_BELOW_RSL")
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


# ---------------------------------------------------------------- dashboard widgets (read-only)
EXPIRY_BUCKETS = [("expired", "Expired", None, -1), ("0-30", "0–30 days", 0, 30), ("30-60", "30–60 days", 31, 60),
                  ("60-90", "60–90 days", 61, 90), ("90-365", "90 days – 1 year", 91, 365)]


def _bucket(days: int) -> str | None:
    for key, _, lo, hi in EXPIRY_BUCKETS:
        if (lo is None and days <= hi) or (lo is not None and lo <= days <= hi):
            return key
    return None


def _claim_value(c: dict) -> float:
    return c["claim_value_inr"] if c["claim_value_inr"] is not None else c["qty_claimed"] * _pts(c.get("sku_code", ""))


def _pending() -> list[dict]:
    return [c for c in D.claims() if c["status"] == "Pending"]


def _batch_rows() -> list[dict]:
    """Every batch in batch_master with expiry bucket, shelf life left and stock held at the C&F agents."""
    as_of = D.as_of()
    stock = defaultdict(int)
    for r in D.latest_snapshot():
        if r["batch_no"]:
            stock[r["batch_no"]] += r["qty_on_hand_packs"]
    out = []
    for b in D.batches().values():
        exp = D.d(b["expiry_date"])
        if not exp:
            continue
        life = _batch_life(b["batch_no"], exp, as_of)
        qty = stock.get(b["batch_no"], 0)
        out.append({"batch_no": b["batch_no"], "sku_code": b["sku_code"],
                    "product": D.skus().get(b["sku_code"], {}).get("product_description", ""),
                    "mfg_date": b["mfg_date"], "expiry_date": b["expiry_date"], "days_to_expiry": life["days_to_expiry"],
                    "rsl_pct": life["rsl_pct"], "stock_at_cnf_packs": qty, "stock_value_inr": round(qty * _pts(b["sku_code"]), 2),
                    "bucket": _bucket(life["days_to_expiry"])})
    return out


def _claim_row(c: dict) -> dict:
    return {"claim_no": c["claim_no"], "claim_date": c["claim_date"], "stockist_code": c["stockist_code"],
            "cnf_code": c["cnf_code"], "sku_code": c["sku_code"], "batch_no": c["batch_no"], "qty_claimed": c["qty_claimed"],
            "value_inr": round(_claim_value(c), 2), "claim_type": c["claim_type"],
            "invoice_ref": c.get("original_invoice_ref") or "",
            "days_open": (D.as_of() - D.d(c["claim_date"])).days if D.d(c["claim_date"]) else None}


def dashboard_stats() -> dict:
    """Headline numbers for the batch-expiry and claims widgets."""
    rows = _batch_rows()
    buckets = []
    for key, label, _, _ in EXPIRY_BUCKETS:
        sel = [r for r in rows if r["bucket"] == key]
        held = [r for r in sel if r["stock_at_cnf_packs"] > 0]
        buckets.append({"key": key, "label": label, "batches": len(sel), "with_stock": len(held),
                        "stock_value_inr": round(sum(r["stock_value_inr"] for r in held), 2),
                        "blocked": key in ("0-30", "30-60")})
    pend = _pending()
    no_inv = [c for c in pend if not (c.get("original_invoice_ref") or "").strip()]
    by_cnf = defaultdict(lambda: [0, 0.0])
    for c in pend:
        by_cnf[c["cnf_code"]][0] += 1
        by_cnf[c["cnf_code"]][1] += _claim_value(c)
    as_of = D.as_of()
    return {
        "as_of": as_of.isoformat(), "batch_buckets": buckets,
        "claims": {
            "pending": len(pend), "pending_inr": round(sum(map(_claim_value, pend)), 2),
            "pending_overdue": sum(1 for c in pend if D.d(c["claim_date"]) and (as_of - D.d(c["claim_date"])).days > P.CN_SETTLEMENT_DAYS),
            "settlement_days": P.CN_SETTLEMENT_DAYS,
            "no_invoice": len(no_inv), "no_invoice_inr": round(sum(map(_claim_value, no_inv)), 2),
            "by_cnf": [{"cnf_code": k, "pending": n, "pending_inr": round(v, 2)}
                       for k, (n, v) in sorted(by_cnf.items(), key=lambda kv: -kv[1][0])],
        },
    }


def dashboard_records(key: str) -> dict:
    """Records behind one widget. Keys: batches:<bucket>, pending, pending_value, pending_no_invoice, pending_cnf:<CF-..>."""
    key = (key or "").strip()
    if key.startswith("batches:"):
        b = key.split(":", 1)[1]
        label = dict((k, l) for k, l, _, _ in EXPIRY_BUCKETS).get(b)
        if not label:
            return {"found": False, "error": f"Unknown expiry bucket '{b}'"}
        # batches still held at a C&F first, then nearest expiry
        rows = sorted((r for r in _batch_rows() if r["bucket"] == b), key=lambda r: (r["stock_at_cnf_packs"] == 0, r["days_to_expiry"]))
        return {"found": True, "title": f"Batches · {label}", "kind": "batch", "rows": [{k: v for k, v in r.items() if k != "bucket"} for r in rows]}
    pend = _pending()
    if key == "pending":
        rows, title = sorted(pend, key=lambda c: c["claim_date"]), "Pending claims"
    elif key == "pending_value":
        rows, title = sorted(pend, key=lambda c: -_claim_value(c)), "Pending claims by value"
    elif key == "pending_no_invoice":
        rows = sorted((c for c in pend if not (c.get("original_invoice_ref") or "").strip()), key=lambda c: c["claim_date"])
        title = "Pending claims without invoice no."
    elif key.startswith("pending_cnf:"):
        cnf = D.norm(key.split(":", 1)[1])
        rows = sorted((c for c in pend if D.norm(c["cnf_code"]) == cnf), key=lambda c: c["claim_date"])
        title = f"Pending claims · {cnf} {D.cnf_codes().get(cnf, '')}".strip()
    else:
        return {"found": False, "error": f"Unknown widget '{key}'"}
    return {"found": True, "title": title, "kind": "claim", "rows": [_claim_row(c) for c in rows]}
