"""5.3 stock tools: read-only lookups over the C&F snapshot, sales and masters."""
from datetime import timedelta

from langchain_core.tools import tool

from agent import data as D
from agent import rules as R

MAX_ROWS = 20


def _cnf(cnf_code: str, city: str = ""):
    return D.resolve_cnf(cnf_code, city) if (cnf_code or city) else None


@tool
def get_batch_expiry(batch_no: str = "", cnf_code: str = "", city: str = "", max_rsl_pct: float = 60, max_days: int = 0) -> dict:
    """Batch expiry risk from the latest C&F snapshot. With batch_no: that batch's expiry, days left, RSL%.
    Otherwise lists batches below max_rsl_pct remaining shelf life (default 60) or, if max_days>0, with fewer
    than max_days to expiry; optionally filtered to one CFA (code like CF-N01 or city)."""
    if batch_no:
        b = D.batches().get(D.norm(batch_no))
        if not b:
            return {"found": False, "batch_no": batch_no}
        rows = [r for r in R.project_at_risk(D.latest_snapshot(), D.as_of()) if r["batch_no"] == D.norm(batch_no)]
        return {"found": True, "batch": b, "at_cfas": rows}
    cnf = _cnf(cnf_code, city)
    if (cnf_code or city) and not cnf:
        return {"found": False, "reason": f"Unknown CFA '{cnf_code or city}'", "known": D.cnf_codes()}
    rows = R.batches_expiring_within(max_days, cnf) if max_days else [r for r in R.batches_below_rsl(cnf) if r["rsl_pct"] < max_rsl_pct]
    return {"found": True, "as_of": D.as_of().isoformat(), "count": len(rows),
            "total_exposure_inr": round(sum(r["exposure_inr"] for r in rows), 2), "rows": rows[:MAX_ROWS]}


@tool
def get_cnf_stock(cnf_code: str = "", city: str = "", sku_code: str = "") -> dict:
    """Stock position by CFA and SKU at the latest snapshot: on hand, cover months, STOCKOUT/LOW/HIGH flag,
    projected expiry at-risk packs and exposure at PTS."""
    cnf = _cnf(cnf_code, city)
    if (cnf_code or city) and not cnf:
        return {"found": False, "reason": f"Unknown CFA '{cnf_code or city}'", "known": D.cnf_codes()}
    rows = R.stock_position(cnf, sku_code or None)
    return {"found": bool(rows), "as_of": D.as_of().isoformat(), "count": len(rows), "rows": rows[:MAX_ROWS]}


@tool
def get_outward_rate(cnf_code: str, sku_code: str) -> dict:
    """Rolling 3-month average monthly outward packs for a SKU at a CFA (latest snapshot)."""
    rows = D.latest_snapshot(D.resolve_cnf(cnf_code), sku_code)
    if not rows:
        return {"found": False}
    return {"found": True, "cnf_code": cnf_code, "sku_code": sku_code, "avg_monthly_outward_packs": rows[0]["avg_monthly_outward_packs"]}


@tool
def get_sales_history(cnf_code: str = "", sku_code: str = "", stockist_code: str = "", months: int = 3) -> dict:
    """Monthly primary-sales packs (invoiced + free) for the last N months, filtered by CFA, SKU and/or stockist."""
    start = D.as_of() - timedelta(days=int(months * 30.44))
    agg = {}
    for s in D.sales():
        dt = D.d(s["invoice_date"])
        if not dt or dt <= start:
            continue
        if cnf_code and D.norm(s["cnf_code"]) != D.norm(cnf_code):
            continue
        if sku_code and s["sku_code"] != D.norm(sku_code):
            continue
        if stockist_code and s["stockist_code"] != D.norm(stockist_code):
            continue
        agg[s["invoice_date"][:7]] = agg.get(s["invoice_date"][:7], 0) + s["invoiced_qty"] + s["free_qty"]
    return {"found": bool(agg), "monthly_packs": dict(sorted(agg.items()))}


@tool
def get_allocation_share(cnf_code: str, sku_code: str) -> dict:
    """Allocation check: CFA's share of national primary for the SKU (derived, last 3 months), allocated monthly
    volume, the SOP 2.2 ceiling of 2 months, excess packs and value at PTS, and CFAs short on the same SKU."""
    cnf = D.resolve_cnf(cnf_code)
    if not cnf:
        return {"found": False, "reason": f"Unknown CFA '{cnf_code}'", "known": D.cnf_codes()}
    if D.norm(sku_code) not in D.skus():
        return {"found": False, "reason": f"Unknown SKU '{sku_code}'"}
    return {"found": True, **R.allocation_excess(cnf, D.norm(sku_code))}


@tool
def get_dispatch_order(invoice_no: str, sku_code: str = "", cnf_code: str = "") -> dict:
    """FEFO dispatch plan for an invoice/order line: eligible batches in expiry order (>=60 days and >=60% RSL),
    excluded batches and any short quantity."""
    return R.dispatch_batches(invoice_no, sku_code or None, D.resolve_cnf(cnf_code) if cnf_code else None)


@tool
def get_fefo_batches(cnf_code: str = "", city: str = "", sku_code: str = "") -> dict:
    """Shipments in the last month that broke FEFO: picked batch vs the earlier-expiry batch that was on hand."""
    cnf = _cnf(cnf_code, city)
    if (cnf_code or city) and not cnf:
        return {"found": False, "reason": f"Unknown CFA '{cnf_code or city}'", "known": D.cnf_codes()}
    rows = R.fefo_violations(cnf, sku_code or None)
    return {"found": True, "as_of": D.as_of().isoformat(), "violations": len(rows),
            "invoices": len({r["invoice_no"] for r in rows}), "packs": sum(r["qty"] for r in rows), "rows": rows[:MAX_ROWS]}


@tool
def get_sku_master(sku_code: str = "") -> dict:
    """SKU master: description, pack, shelf life months, PTS, MRP. Without a code, lists all SKU codes."""
    if not sku_code:
        return {"skus": {k: v["product_description"] for k, v in D.skus().items()}}
    r = D.skus().get(D.norm(sku_code))
    return {"found": True, **r} if r else {"found": False, "sku_code": sku_code}


STOCK_TOOLS = [get_batch_expiry, get_cnf_stock, get_outward_rate, get_sales_history, get_allocation_share,
               get_dispatch_order, get_fefo_batches, get_sku_master]
