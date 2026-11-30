"""Read-only CSV loaders and indexes. Every exact fact comes from here."""
import csv
import os
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def as_of() -> date:
    """Reference 'today'. Defaults to the latest stock snapshot so answers are reproducible."""
    return date.fromisoformat(os.getenv("AS_OF", latest_snapshot_date()))


def norm(x) -> str:
    return (x or "").strip().upper()


def d(s: str):
    try:
        return date.fromisoformat(s.strip()) if s and s.strip() else None
    except ValueError:
        return None


def _read(name: str) -> list[dict]:
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def skus() -> dict:
    return {norm(r["sku_code"]): r for r in _read("sku_master.csv")}


@lru_cache(maxsize=1)
def batches() -> dict:
    return {norm(r["batch_no"]): {**r, "sku_code": norm(r["sku_code"])} for r in _read("batch_master.csv")}


@lru_cache(maxsize=1)
def stockists() -> dict:
    return {norm(r["stockist_code"]): r for r in _read("stockist_master.csv")}


@lru_cache(maxsize=1)
def sales() -> list[dict]:
    rows = _read("primary_sales.csv")
    for r in rows:
        for k in ("ordered_qty", "invoiced_qty", "free_qty"):
            r[k] = int(float(r[k] or 0))
        for k in ("pts_inr", "net_value_inr"):
            r[k] = float(r[k] or 0)
        r["batch_no"] = norm(r["batch_no"])
        r["stockist_code"] = norm(r["stockist_code"])
        r["sku_code"] = norm(r["sku_code"])
    return rows


@lru_cache(maxsize=1)
def sales_by_invoice() -> dict:
    out = defaultdict(list)
    for r in sales():
        out[norm(r["invoice_no"])].append(r)
    return out


@lru_cache(maxsize=1)
def sales_by_stockist_batch() -> dict:
    out = defaultdict(list)
    for r in sales():
        if r["batch_no"]:
            out[(r["stockist_code"], r["batch_no"])].append(r)
    return out


@lru_cache(maxsize=1)
def claims() -> list[dict]:
    rows = _read("expiry_claims.csv")
    for r in rows:
        r["qty_claimed"] = int(float(r["qty_claimed"] or 0))
        r["claim_value_inr"] = float(r["claim_value_inr"]) if r["claim_value_inr"] else None  # blank = not stated
        r["batch_no"] = norm(r["batch_no"])
        r["stockist_code"] = norm(r["stockist_code"])
    return rows


@lru_cache(maxsize=1)
def claims_by_no() -> dict:
    return {norm(r["claim_no"]): r for r in claims()}


@lru_cache(maxsize=1)
def emails_by_id() -> dict:
    """claim_emails.csv keyed by EML-xxx (stockist emails sent to the claims mailbox)."""
    return {norm(r["email_id"]): r for r in _read("claim_emails.csv")}


def email_ids(text: str) -> list[str]:
    import re
    return [norm(m) for m in re.findall(r"\bEML-\d+\b", text or "", flags=re.I)]


@lru_cache(maxsize=1)
def snapshot() -> list[dict]:
    rows = _read("cnf_stock_snapshot.csv")
    for r in rows:
        r["qty_on_hand_packs"] = int(float(r["qty_on_hand_packs"] or 0))
        r["avg_monthly_outward_packs"] = float(r["avg_monthly_outward_packs"] or 0)
        r["batch_no"] = norm(r["batch_no"])
        r["sku_code"] = norm(r["sku_code"])
    return rows


@lru_cache(maxsize=1)
def latest_snapshot_date() -> str:
    return max(r["snapshot_date"] for r in snapshot())


def latest_snapshot(cnf_code: str | None = None, sku_code: str | None = None) -> list[dict]:
    last = latest_snapshot_date()
    return [r for r in snapshot() if r["snapshot_date"] == last
            and (not cnf_code or norm(r["cnf_code"]) == norm(cnf_code))
            and (not sku_code or r["sku_code"] == norm(sku_code))]


@lru_cache(maxsize=1)
def cnf_codes() -> dict:
    """cnf_code -> city."""
    return {norm(r["cnf_code"]): r["cnf_city"] for r in snapshot()}


def resolve_cnf(code: str | None = None, city: str | None = None) -> str | None:
    """Map a CFA code or city to a known cnf_code; None if it cannot be matched."""
    codes = cnf_codes()
    if code and norm(code) in codes:
        return norm(code)
    if city:
        for c, ct in codes.items():
            if ct.strip().lower() == city.strip().lower():
                return c
    return None
