"""Common graph state and the structured-output schemas the model fills."""
import operator
from typing import Annotated, Literal, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


def merge_dicts(left: dict, right: dict) -> dict:
    return {**(left or {}), **(right or {})}


class GraphState(TypedDict, total=False):
    question: str
    query_type: Literal["claim", "stock", "reject"]
    gate_reason: str
    messages: Annotated[list[AnyMessage], add_messages]
    claim_fields: dict
    claim_email: dict  # claim_emails.csv row when the question cites EML-xxx
    claim_lines: list  # one dict per claim line (header fields merged in); length 1 for a single claim
    stock_query: dict
    facts: Annotated[dict, merge_dicts]          # tool name -> list of results
    evidence: Annotated[list, operator.add]      # human-readable tool evidence
    claim_trips: int
    stock_trips: int
    claim_status: str                            # APPROVE | REJECT | ESCALATE | STATUS | PARTIAL | NEED_INFO
    claim_reason: str
    stock_risk: str                              # LOW | MEDIUM | HIGH | UNKNOWN, or INFO | NOT_FOUND for fact_lookup
    stock_risk_value_inr: float
    reason_codes: list
    findings: dict
    next_action: str
    escalate_to: str
    escalation_reason: str
    explanation: str
    answer: str
    trace: Annotated[list, operator.add]


class ClaimFields(BaseModel):
    """4.1 extract_claim: only what the user wrote. Leave a field null if it is not stated."""
    intent: Literal["review", "status", "validate_amount"] = Field(description="review=decide approve/reject, status=check claim status, validate_amount=check claimed value")
    claim_no: Optional[str] = Field(None, description="Claims-register number like CLM-2404-04177 only. Never an email id (EML-...), invoice or batch. Null for a new claim.")
    stockist_code: Optional[str] = Field(None, description="Like STK0043")
    stockist_name: Optional[str] = None
    cnf_code: Optional[str] = Field(None, description="Like CF-N01")
    sku_code: Optional[str] = Field(None, description="Like PFL1001")
    product: Optional[str] = None
    batch_no: Optional[str] = None
    qty_claimed: Optional[int] = None
    claim_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    expiry_date_as_claimed: Optional[str] = Field(None, description="YYYY-MM-DD; month-end if only month given")
    invoice_ref: Optional[str] = Field(None, description="Like INV/N02/2506/039882")
    claimed_value_inr: Optional[float] = None
    claim_type: Optional[Literal["Near expiry", "Expired", "Breakage in transit", "Short supply"]] = None
    lines: list["ClaimLine"] = Field(default_factory=list, description=(
        "Fill ONLY when the text lists two or more products/batches to claim (e.g. a table or list): one entry per line, "
        "in order. Leave empty for a single claim. Shared details (stockist, claim date, claim type) stay at the top level."))


class ClaimLine(BaseModel):
    """One product line of a multi-line claim."""
    product: Optional[str] = None
    sku_code: Optional[str] = Field(None, description="Only a code like PFL1001")
    batch_no: Optional[str] = None
    qty_claimed: Optional[int] = None
    expiry_date_as_claimed: Optional[str] = Field(None, description="YYYY-MM-DD; month-end if only month given")
    invoice_ref: Optional[str] = None
    claimed_value_inr: Optional[float] = None
    claim_type: Optional[Literal["Near expiry", "Expired", "Breakage in transit", "Short supply"]] = None


ClaimFields.model_rebuild()


class StockQuery(BaseModel):
    """5.1 extract_stock_risk."""
    intent: Literal["shelf_life_lt_60pct", "fefo_violation", "dispatch_batches", "expiry_lt_60d", "allocation_excess",
                    "stock_position", "fact_lookup"]
    cnf_code: Optional[str] = Field(None, description="Like CF-N01 (CN-101/CFA-101 style codes are passed as written)")
    city: Optional[str] = None
    sku_code: Optional[str] = None
    batch_no: Optional[str] = None
    invoice_no: Optional[str] = None
    stockist_code: Optional[str] = None
