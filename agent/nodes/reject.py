"""Reject (plain code): refuse politely and say what is in scope."""


def reject(state: dict) -> dict:
    msg = (f"I can't help with that. {state.get('gate_reason', '')}\n\nI can: review an expiry/NE claim, check a claim's "
           "status, validate a claim amount; list batches below 60% shelf life or under 60 days to expiry; find FEFO "
           "breaches; plan FEFO batches for an invoice; check a CFA's allocation for excess stock.")
    return {"answer": msg, "trace": ["reject"]}
