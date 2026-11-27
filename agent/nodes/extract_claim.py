"""4.1 extract_claim (model, structured output): read a claim question or messy stockist email into fields."""
from agent.nodes import common
from agent.state import ClaimFields

SYSTEM = ("Extract claim fields from the user's text (it may be a stockist email). Copy codes exactly as written. "
          "Leave a field null if it is not in the text. Never guess numbers. Expiry given as a month -> last day of that month.")


def extract_claim(state: dict) -> dict:
    llm = common.get_llm().with_structured_output(ClaimFields)
    fields = llm.invoke([("system", SYSTEM), ("human", state["question"])])
    data = fields.model_dump() if hasattr(fields, "model_dump") else dict(fields)
    return {"claim_fields": data, "trace": [f"4.1 extract_claim: {({k: v for k, v in data.items() if v})}"]}
