"""3. Query Router (conditional edge): claim | stock | reject."""


def query_router(state: dict) -> str:
    return {"claim": "extract_claim", "stock": "extract_stock_risk"}.get(state.get("query_type"), "reject")
