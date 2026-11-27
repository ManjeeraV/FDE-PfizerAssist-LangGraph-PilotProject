"""1. Input Message (plain code): normalise the question and initialise the state."""
from langchain_core.messages import HumanMessage


def input_message(state: dict) -> dict:
    q = " ".join((state.get("question") or "").split())
    return {"question": q, "messages": [HumanMessage(q)], "claim_trips": 0, "stock_trips": 0,
            "trace": ["1 input_message"]}
