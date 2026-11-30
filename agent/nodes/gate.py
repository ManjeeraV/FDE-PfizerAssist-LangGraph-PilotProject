"""2. Gate (plain code): validate_and_classify_query. Validates scope and identifies the query type."""
import re

MAX_LEN = 4000

BLOCK = [r"ignore (all |the )?(previous|above) instructions", r"system prompt", r"\bjailbreak\b",
         r"\b(update|delete|insert|drop|modify|write)\b.{0,40}\b(database|erp|sap|record|table|ledger)\b",
         r"\b(password|login|log-in|credential)s?\b", r"\b(patient|prescription|doctor's name|hcp)\b"]
# "claim" and "return" match as substrings: claims, claimed, qty_claimed, returned, returning, return_request
CLAIM_WORDS = [r"claim", r"return", r"\bexp\b", r"\bexpire\b", r"\bexpiring\b", r"\bexpiry\b", r"\bclm-\d", r"credit note", r"\bcn\b", r"\brefund", r"\bnear expiry\b",
               r"\bbreakage\b", r"\bshort supply claim", r"\bapprove\b", r"\breject\b", r"\bresend", r"\bstrips\b",
               r"claimed value", r"claim amount"]
# a SKU code or the word SKU counts for stock: "SKU PFL1002", "tell me about PFL1201"
STOCK_WORDS = [r"\bstock\b", r"\bpfl\d{4}\b", r"\bskus?\b", r"\bbatch(es)?\b", r"shelf life", r"\bfefo\b", r"\bdispatch", r"\ballocation",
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


def find_claim_email(question: str) -> dict | None:
    """An EML- reference means a claims-mailbox email: always the claim branch."""
    from agent import data
    for eid in data.email_ids(question):
        row = data.emails_by_id().get(eid)
        if row:
            return row
    return None


def gate(state: dict) -> dict:
    q = state.get("question", "")
    email = find_claim_email(q)
    if email and not any(re.search(p, q.lower()) for p in BLOCK):
        why = f"claim email {email['email_id']} from {email['from_name']} ({email['stockist_code_by_mailbox_rule'] or 'no mailbox stockist'})"
        return {"query_type": "claim", "gate_reason": why, "claim_email": email, "trace": [f"2 gate: claim ({why})"]}
    if not email and re.search(r"\bEML-\d+\b", q, re.I):
        return {"query_type": "reject", "gate_reason": "Email reference not found in the claims mailbox.",
                "trace": ["2 gate: reject (EML- id not found)"]}
    qt, why = validate_and_classify_query(q)
    return {"query_type": qt, "gate_reason": why, "trace": [f"2 gate: {qt} ({why})"]}
