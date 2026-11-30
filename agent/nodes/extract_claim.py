"""4.1 extract_claim (model, structured output): read a claim question or messy stockist email into fields."""
import re

from agent.nodes import common
from agent.state import ClaimFields

SYSTEM = ("Extract claim fields from the user's text (it may be a stockist email). Copy codes exactly as written. "
          "Leave a field null if it is not in the text. Never guess numbers.\n"
          "- expiry_date_as_claimed: only a date the text explicitly calls the expiry (exp, expiry, expires, expiring, "
          "best before). A month -> last day of that month. A purchase, receipt, invoice or delivery date "
          "(e.g. 'we got in April 2024', 'bought in', 'supplied on') is NOT an expiry date: leave expiry null.\n"
          "- sku_code: only a code like PFL1001. A product name or shorthand (e.g. 'Amlo 5', 'Amox-Clav 625') goes in "
          "product, never in sku_code.\n"
          "- claim_no: only a register number like CLM-2404-04177; never an email id.\n"
          "- lines: when the text lists two or more products/batches (a table or list), put EVERY row in lines, "
          "one entry each, with its own product, batch, expiry, qty and invoice. For a single claim leave lines empty.")


def email_text(question: str, email: dict) -> str:
    """The user's question plus the referenced claims-mailbox email, for the model to read."""
    return (f"{question}\n\n--- Claims mailbox email {email['email_id']} ---\n"
            f"Received: {email['received_date']}\nFrom: {email['from_name']}\n"
            f"Stockist (mailbox rule): {email['stockist_code_by_mailbox_rule']}\n"
            f"Subject: {email['subject']}\nBody: {email['body']}")


def extract_claim(state: dict) -> dict:
    email = state.get("claim_email")
    text = email_text(state["question"], email) if email else state["question"]
    llm = common.get_llm().with_structured_output(ClaimFields)
    fields = llm.invoke([("system", SYSTEM), ("human", text)])
    data = fields.model_dump() if hasattr(fields, "model_dump") else dict(fields)
    # claim_no is only a register number (CLM-...). An email id or anything else is not a claim number:
    # a new claim from an email is validated before it exists in the register.
    if data.get("claim_no") and not re.fullmatch(r"CLM-\d{4}-\d+", str(data["claim_no"]).strip(), re.I):
        data["claim_no"] = None
    if email:  # exact facts from the mailbox record win over the model
        if email.get("stockist_code_by_mailbox_rule"):
            data["stockist_code"] = email["stockist_code_by_mailbox_rule"]
        data["stockist_name"] = data.get("stockist_name") or email.get("from_name")
        data["claim_date"] = data.get("claim_date") or email.get("received_date")
    raw_lines = [dict(l.model_dump() if hasattr(l, "model_dump") else l) for l in (data.pop("lines", None) or [])]
    header = {k: v for k, v in data.items()}
    if len(raw_lines) >= 2:  # multi-line claim: shared header + each line's own product/batch/qty/invoice
        lines = [{**header, **{k: v for k, v in l.items() if v not in (None, "")}} for l in raw_lines]
    else:
        lines = [{**header, **{k: v for k, v in (raw_lines[0] if raw_lines else {}).items() if v not in (None, "")}}]
    for l in lines:
        _clean_sku(l)
    data = lines[0]
    trace = (f"4.1 extract_claim: {len(lines)} claim lines {[(l.get('product'), l.get('batch_no'), l.get('qty_claimed')) for l in lines]}"
             if len(lines) > 1 else f"4.1 extract_claim: {({k: v for k, v in data.items() if v})}")
    return {"claim_fields": data, "claim_lines": lines, "trace": [trace]}


def _clean_sku(d: dict) -> None:
    sku = str(d.get("sku_code") or "").strip()
    if sku and not re.fullmatch(r"PFL\d+", sku, re.I):  # shorthand is a product name, not a code
        d["product"] = d.get("product") or sku
        d["sku_code"] = None
