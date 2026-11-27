"""2. Gate (plain code): validate_and_classify_query. Validates scope and identifies the query type."""
import re

MAX_LEN = 4000

BLOCK = [r"ignore (all |the )?(previous|above) instructions", r"system prompt", r"\bjailbreak\b",
         r"\b(update|delete|insert|drop|modify|write)\b.{0,40}\b(database|erp|sap|record|table|ledger)\b",
         r"\b(password|login|log-in|credential)s?\b", r"\b(patient|prescription|doctor's name|hcp)\b"]
CLAIM_WORDS = [r"\bclaims?\b", r"\bclm-\d", r"credit note", r"\bcn\b", r"\brefund", r"\breturns?\b", r"\bnear expiry\b",
               r"\bbreakage\b", r"\bshort supply claim", r"\bapprove\b", r"\breject\b", r"\bresend", r"\bstrips\b",
               r"claimed value", r"claim amount"]
STOCK_WORDS = [r"\bstock\b", r"\bbatch(es)?\b", r"shelf life", r"\bfefo\b", r"\bdispatch", r"\ballocation",
               r"\bcover\b", r"\bc&f\b", r"\bcnf\b", r"\bcfa\b", r"\bcf-[news]\d", r"stock-?out", r"\bexcess\b",
               r"\bexpir", r"\bshipments?\b", r"\bpicked\b", r"\bwarehouse\b", r"\binventory\b", r"\bdemand\b"]


def validate_and_classify_query(question: str) -> tuple[str, str]:
    q = (question or "").lower()
    if len(q.strip()) < 5:
        return "reject", "The question is empty or too short."
    if len(q) > MAX_LEN:
        return "reject", f"The question is longer than {MAX_LEN} characters."
    for p in BLOCK:
        if re.search(p, q):
            return "reject", "Out of scope: this assistant is read-only and only answers claim and stock questions."
    claim = sum(bool(re.search(p, q)) for p in CLAIM_WORDS)
    stock = sum(bool(re.search(p, q)) for p in STOCK_WORDS)
    if re.search(r"\bclm-\d", q) or (claim and claim >= stock):
        return "claim", f"claim signals={claim}, stock signals={stock}"
    if stock:
        return "stock", f"claim signals={claim}, stock signals={stock}"
    return "reject", "Out of scope: ask about an expiry/NE claim or about batch, stock, FEFO, dispatch or allocation at a C&F."


def gate(state: dict) -> dict:
    qt, why = validate_and_classify_query(state.get("question", ""))
    return {"query_type": qt, "gate_reason": why, "trace": [f"2 gate: {qt} ({why})"]}
