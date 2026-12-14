"""Policy constants with source clause references.

Sources: CO-POL-014 v4.2 (Trade Terms & Returns), SC-AGR-CF-003 (C&F Agreement & SOP),
FIN-QBR-FY27Q1-GM (QBR Finance Pack scorecard), CE-BRF-2026-07 (Company & Channel Overview).
"""

# --- Claims: CO-POL-014 Section 5 ---
NEAR_EXPIRY_WINDOW_DAYS = 90          # 5.2 from 90 days before expiry to expiry
EXPIRED_WINDOW_DAYS = 90              # 5.2 expiry to 90 days after; never accepted beyond
TRANSIT_WINDOW_DAYS = 7               # 5.2 breakage / short supply: within 7 days of invoice
VALUE_TOLERANCE_PCT = 1.0             # valuation check tolerance vs qty x PTS (5.7)
CN_SETTLEMENT_DAYS = 30               # 5.6 Commercial Finance raises CN within 30 days
CNF_VERIFICATION_WORKING_DAYS = 10    # 5.6 / SOP 2.6.4
CLAIM_LINE_FEE_INR = 45               # SC-AGR-CF-003 5.1

# --- Stock: CO-POL-014 Section 7, SC-AGR-CF-003 Schedule 2 ---
MIN_RSL_PCT_AT_DISPATCH = 60          # 7.1 RSL >= 60% of total shelf life on invoice date
MIN_DAYS_TO_EXPIRY_DISPATCH = 60      # 7.1 / SOP 2.3.4: <60 days -> blocked
TOPUP_MONTHS = 2.0                    # SOP 2.2 stock topped up to 2 months of allocated volume
MAX_SHIPMENT_MONTHS = 1.2             # SOP 2.2 one shipment <= 1.2 months
LOW_COVER_MONTHS = 1.0                # low-cover flag (below one month of outward)
RETURN_TO_CDC_DAYS = (10, 14)         # SOP 2.5
FEFO_LOOKBACK_DAYS = 31               # "last one month" of shipments

# --- QBR scorecard context (FIN-QBR-FY27Q1-GM) ---
QBR = {"claims_pct_primary_q1fy27": 2.75, "claim_to_cn_tat_days": 46, "fill_rate_q1fy27": 90.9,
       "foc_pct_primary_q1fy27": 3.69, "foc_cap_pct": 3.0}

# --- Named owners (Company Overview section 4, QBR minutes) ---
OWNERS = {
    "claims": "Neha Bansal (Controller, Commercial Finance)",
    "area_manager": "Area Manager of the stockist's territory (CO-POL-014 5.4)",
    "cnf_verifier": "C&F verifier at the billing CFA (SOP 2.6)",
    "supply_chain": "Kavita Rao (Head, Supply Chain)",
    "allocation": "Vaishali Kapoor (Lead, Demand Planning)",
    "east_rdm": "Subhajit Banerjee (RDM East)",
    "sales": "Arjun Sethi (NSM, Primary Care)",
}

CLAIM_POLICY_TEXT = """CO-POL-014 v4.2 Section 5 (Returns and claims):
5.1 No saleable returns; only NE, expired, BED; received at the CFA that billed the stock.
5.2 Windows: Near expiry = 90 days before expiry to expiry date; Expired = expiry to 90 days after;
Breakage in transit / Short supply = within 7 days of invoice. Outside window -> reject. >90 days after expiry never accepted.
5.3 Valid claim: signed form (SKU, batch, expiry, qty), original Pfizer invoice number, physical stock.
5.4 No invoice ref: C&F may verify on stockist purchase ledger WITH written Area Manager approval.
5.5 Quantity claimed for a batch must not exceed packs of that batch invoiced to that stockist incl. free packs.
5.6 C&F verifies within 10 working days, checks earlier claims on same stockist+batch; Commercial Finance raises CN within 30 days.
5.7 Valued at PTS in force on claim date; CN references the original supply.
SOP 2.6 (SC-AGR-CF-003): log, check window/invoice/qty, search duplicates, verify, send to Commercial Finance.
QBR Q1 FY27: claims 2.75% of primary (rising), claim-to-CN TAT 46 days vs 30 policy; duplicate-claim risk raised by Controller."""

STOCK_POLICY_TEXT = """CO-POL-014 7.1: invoiced stock must have >=60% residual shelf life; CFAs must not dispatch stock with <60 days to expiry.
7.2: stock <60 days to expiry is blocked and destroyed; write-off against inventory provision.
SC-AGR-CF-003 6.3 / SOP 2.3: pick FEFO at batch level; any other batch needs a logged supervisor override; FEFO target 100%.
SOP 2.2: monthly replenishment; stock topped up to 2 months of allocated volume; one shipment <= 1.2 months.
SOP 2.5: no agent-to-agent transfers; excess returns to CDC need RDM request + Head of Supply Chain approval (10-14 days).
Values at PTS from sku_master (Company Overview 5.1). QBR Q1 FY27: fill rate 90.9% (falling), Lucknow lowest; Kolkata asked to hold replenishment."""

# --- Pilot risk banding (not in a source document; agreed pilot thresholds, change here) ---
HIGH_RISK_EXPOSURE_INR = 100_000      # >= INR 1 lakh at PTS at risk -> HIGH
DAYS_PER_MONTH = 30.44

# --- Model token prices for the usage/cost display (USD per 1M tokens, gpt-4o-mini list price; change here) ---
PRICE_INPUT_PER_M_USD = 0.15
PRICE_OUTPUT_PER_M_USD = 0.60
