"""4.3 claim tools: read-only lookups. Exact facts only; found=False when a record is missing."""
from langchain_core.tools import tool

from agent import data as D
from agent import rules as R

MAX_ROWS = 15


def batch_record(batch_no: str) -> dict:
    row = D.batches().get(D.norm(batch_no))
    if row is None:
        return {"found": False, "batch_no": batch_no, "reason": "No such batch in the batch master"}
    return {"found": True, **D.skus().get(row["sku_code"], {}), **row}


@tool
def lookup_claim(claim_no: str) -> dict:
    """Look up one claim in the claims register by claim number (CLM-yymm-nnnnn): stockist, CFA, SKU, batch,
    claimed expiry, qty, value, type, invoice ref, status, verifier, credit note and remarks."""
    r = D.claims_by_no().get(D.norm(claim_no))
    if not r:
        return {"found": False, "claim_no": claim_no, "reason": "Not in claims register"}
    return {"found": True, **r, "cn_status": R.cn_status(r)}


@tool
def lookup_invoice_lines(invoice_no: str = "", stockist_code: str = "", batch_no: str = "") -> dict:
    """Primary-sales invoice lines. Give invoice_no, or stockist_code + batch_no to get every line of that batch
    billed to that stockist with totals of invoiced and free packs."""
    if invoice_no:
        rows = D.sales_by_invoice().get(D.norm(invoice_no), [])
        if not rows:
            return {"found": False, "invoice_no": invoice_no, "reason": "Invoice not found"}
        return {"found": True, "lines": rows[:MAX_ROWS]}
    if stockist_code and batch_no:
        rows = D.sales_by_stockist_batch().get((D.norm(stockist_code), D.norm(batch_no)), [])
        return {"found": bool(rows), **R.billed_qty(stockist_code, batch_no), "lines": rows[:MAX_ROWS]}
    return {"found": False, "reason": "Give invoice_no, or stockist_code and batch_no"}


@tool
def lookup_batch(batch_no: str) -> dict:
    """Look up one batch: SKU, product, mfg date, expiry date, PTS. found=False if it does not exist."""
    return batch_record(batch_no)


@tool
def lookup_sku(sku_code: str = "", product_text: str = "") -> dict:
    """SKU master by code, or search by product words (e.g. 'Amox-Clav 625'): description, pack, shelf life, PTS, MRP."""
    if sku_code:
        r = D.skus().get(D.norm(sku_code))
        return {"found": True, **r} if r else {"found": False, "sku_code": sku_code}
    words = [w for w in product_text.lower().replace("-", " ").split() if len(w) > 2]
    hits = [r for r in D.skus().values() if words and all(w[:4] in r["product_description"].lower() for w in words[:2])]
    return {"found": bool(hits), "matches": hits[:5]}


@tool
def find_duplicate_claims(stockist_code: str, batch_no: str) -> dict:
    """Every earlier (non-rejected) claim on the same stockist and batch, with qty and credit note status."""
    prior = R.earlier_claims(stockist_code, batch_no)
    return {"count": len(prior), "total_qty_claimed": sum(c["qty_claimed"] for c in prior),
            "claims": [{k: c[k] for k in ("claim_no", "claim_date", "qty_claimed", "claim_value_inr", "claim_type",
                                          "status", "credit_note_no", "remarks")} for c in prior[:MAX_ROWS]]}


CLAIM_TOOLS = [lookup_claim, lookup_invoice_lines, lookup_batch, lookup_sku, find_duplicate_claims]
