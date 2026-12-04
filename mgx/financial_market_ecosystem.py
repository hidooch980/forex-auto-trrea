"""MGX Financial Market Ecosystem v2 target blueprint.

This is a research/simulation architecture registry. It does not create a
licensed exchange, broker, custodian, clearing house, payment system, staff,
deployed agents, market connectivity or live execution capability.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class InstitutionId(str, Enum):
    EXCHANGE = "MGX_EXCHANGE"
    TRADING = "MGX_TRADING"
    INVESTMENT = "MGX_INVESTMENT"
    CAPITAL = "MGX_CAPITAL"
    CLEARING = "MGX_CLEARING_SETTLEMENT"
    REGULATION = "MGX_REGULATION_AUDIT"
    TECHNOLOGY = "MGX_TECHNOLOGY_INTELLIGENCE"


@dataclass(frozen=True)
class Institution:
    institution_id: InstitutionId
    name: str
    mandate: str
    units: tuple[str, ...]
    outputs: tuple[str, ...]
    prohibited: tuple[str, ...]


INSTITUTIONS = (
    Institution(InstitutionId.EXCHANGE, "MGX Exchange",
        "Market design, instrument admission research, price discovery and market integrity analytics.",
        ("Market Design", "Listing & Instrument Admission Research", "Market Operations Research",
         "Order Book Intelligence", "Market Surveillance", "Market Making Research",
         "Auction & Price Discovery", "Session Management", "Halt & Circuit Breaker Research",
         "Market Integrity"),
        ("Market structure dossiers", "Instrument eligibility records", "Surveillance alerts",
         "Market-quality reports"),
        ("claiming_exchange_license", "operating_public_order_book", "live_order_execution",
         "market_manipulation", "fabricated_market_data")),
    Institution(InstitutionId.TRADING, "MGX Trading",
        "Research and validation of trading methods and algorithmic strategies.",
        ("Forex Trading Research", "Digital Asset Trading Research", "Equity & Index Research",
         "Commodities Research", "Algorithmic Trading Lab", "Expert Advisor Engineering",
         "Smart Execution Research", "Order Management Research", "Strategy Portfolio",
         "Trade Performance Analytics"),
        ("Strategy specifications", "Backtest and shadow reports", "EA source artifacts",
         "Execution-quality studies"),
        ("live_order_execution", "broker_credential_storage", "unapproved_risk_limit_changes")),
    Institution(InstitutionId.INVESTMENT, "MGX Investment",
        "Longer-horizon asset valuation, allocation and portfolio construction research.",
        ("Strategic Investment Research", "Asset Allocation", "Equity Valuation",
         "Fixed Income Research", "Digital Asset Investment", "Global Macro Investment",
         "Alternative Investment Research", "Investment Committee", "Portfolio Construction",
         "Performance Attribution"),
        ("Investment theses", "Allocation scenarios", "Valuation and risk ranges"),
        ("custody_of_client_assets", "personalized_unlicensed_advice", "investment_execution")),
    Institution(InstitutionId.CAPITAL, "MGX Capital",
        "Internal capital planning, treasury analytics, liquidity and financial control research.",
        ("Treasury Intelligence", "Capital Planning", "Liquidity Management",
         "Cash Flow Research", "Financial Planning", "Capital Allocation",
         "Exposure Management", "Financial Reporting", "Budget & Cost Control",
         "Capital Preservation"),
        ("Capital and liquidity dashboards", "Budget variance reports", "Exposure statements"),
        ("bank_account_control", "fund_transfers", "custody", "autonomous_risk_limit_changes")),
    Institution(InstitutionId.CLEARING, "MGX Clearing & Settlement",
        "Simulated post-trade lifecycle, reconciliation and ledger controls.",
        ("Trade Capture Simulation", "Trade Matching", "Clearing Simulation",
         "Settlement Workflow Simulation", "Reconciliation", "Position Ledger",
         "Cash Ledger Simulation", "Corporate Actions Research", "Collateral & Margin Research",
         "Settlement Failure Analysis"),
        ("Simulated trade lifecycle", "Reconciliation breaks", "Ledger integrity reports"),
        ("real_money_settlement", "custody", "payment_instructions", "client_asset_transfer")),
    Institution(InstitutionId.REGULATION, "MGX Regulation & Audit",
        "Independent internal control design, compliance research, conduct monitoring and audit.",
        ("Regulatory Intelligence", "Compliance Monitoring", "AML/KYC Requirements Research",
         "Market Abuse Detection", "Conflict of Interest Review", "Internal Controls",
         "Independent Financial Audit", "Cybersecurity Audit", "Model Risk Governance",
         "Incident Investigation"),
        ("Compliance gap register", "Audit findings", "Model-risk opinions", "Incident reports"),
        ("claiming_regulatory_authority", "self_approval", "veto_override", "legal_advice_without_counsel")),
    Institution(InstitutionId.TECHNOLOGY, "MGX Technology & Intelligence",
        "Shared technology, data, AI, security and research infrastructure for all institutions.",
        ("AI Research Infrastructure", "Multi-Agent Orchestration", "Quantitative Computing",
         "Market Data Engineering", "News Intelligence", "Broker Intelligence",
         "Economic Intelligence", "Forecasting Systems", "Data Quality & Provenance",
         "Cybersecurity & Identity", "Audit Ledger", "Automated Testing & CI"),
        ("Versioned research services", "Data lineage", "Model evaluations", "Security evidence"),
        ("fabricated_data", "credential_exfiltration", "policy_bypass",
         "unauthorized_external_services", "autonomous_live_execution")),
)

@dataclass(frozen=True)
class MarketHallSpec:
    hall_id: str
    name: str
    scope: str
    required_identity_fields: tuple[str, ...]
    special_risks: tuple[str, ...]


MARKET_HALLS = (
    MarketHallSpec("H01", "Forex Hall", "OTC currency pairs and venue-specific FX instruments",
        ("base_currency", "quote_currency", "provider", "venue_or_counterparty", "contract_spec", "as_of_utc"),
        ("fragmented_liquidity", "broker_specific_prices", "rollover_and_swap", "no_single_consolidated_order_book")),
    MarketHallSpec("H02", "Digital Asset Hall", "Canonical crypto assets and venue-specific markets",
        ("chain_id", "contract_address_or_native_asset_id", "venue", "quote_asset", "as_of_utc"),
        ("bridge_and_custody_risk", "token_unlocks", "wash_volume", "contract_migration")),
    MarketHallSpec("H03", "Equity Hall", "Listed equities and share classes",
        ("issuer_id", "security_id", "listing_venue", "currency", "corporate_action_basis", "as_of_utc"),
        ("corporate_actions", "delisting_and_survivorship", "trading_halts")),
    MarketHallSpec("H04", "Index Hall", "Cash indices and index-linked instruments",
        ("index_provider", "index_methodology", "instrument_type", "venue", "as_of_utc"),
        ("methodology_changes", "constituent_revisions", "derivative_basis")),
    MarketHallSpec("H05", "Commodity Hall", "Physical commodities, futures and spot references",
        ("commodity_grade", "delivery_location", "contract_month", "venue", "roll_method", "as_of_utc"),
        ("basis_and_storage", "expiry_and_roll", "physical_delivery")),
    MarketHallSpec("H06", "Macro Hall", "Economic releases and macroeconomic time series",
        ("series_id", "publisher", "observation_period", "release_time_utc", "vintage_id"),
        ("revisions", "release_calendar", "vintage_and_lookahead_bias")),
    MarketHallSpec("H07", "Fixed Income Hall", "Sovereign and corporate bonds",
        ("issuer_id", "security_id", "maturity", "coupon", "currency", "seniority", "as_of_utc"),
        ("duration_and_convexity", "credit_default", "liquidity_and_settlement")),
    MarketHallSpec("H08", "Derivatives Hall", "Options, futures, swaps and structured derivatives",
        ("underlying_id", "contract_id", "expiry", "strike_or_terms", "multiplier", "venue", "as_of_utc"),
        ("nonlinear_exposure", "margin_and_gap_risk", "expiry_and_assignment")),
    MarketHallSpec("H09", "ETF & Fund Hall", "Exchange traded funds and investment funds",
        ("fund_id", "share_class", "domicile", "benchmark", "nav_timestamp", "venue"),
        ("nav_premium_discount", "tracking_error", "fund_liquidity")),
    MarketHallSpec("H10", "Credit Hall", "Credit spreads, loans and credit-risk references",
        ("issuer_id", "obligation_id", "seniority", "currency", "rating_source", "as_of_utc"),
        ("default_and_recovery", "rating_lag", "counterparty_exposure")),
    MarketHallSpec("H11", "Currency & Rates Hall", "Rates curves, money markets and currency funding",
        ("curve_id", "currency", "tenor", "fixing_source", "observation_time_utc"),
        ("fixing_conventions", "basis_and_funding", "central_bank_policy")),
    MarketHallSpec("H12", "Alternative Assets Hall", "Real assets and alternative investment research",
        ("asset_id", "valuation_method", "valuation_date", "jurisdiction", "source_id"),
        ("illiquidity", "valuation_staleness", "ownership_and_legal_title")),
)

# Cross-cutting capabilities absent or under-specified in a basic trading think tank.
CONTROL_CAPABILITIES = (
    ("C01", "Legal Entity & Jurisdiction Registry", "Entity identity, domicile, licensing perimeter and jurisdiction mapping"),
    ("C02", "Counterparty & Concentration Risk", "Issuer, broker, venue, custodian and settlement-counterparty exposure"),
    ("C03", "Custody & Asset Ownership Controls", "Ownership evidence, segregation concepts and custody risk research; no custody operation"),
    ("C04", "Collateral, Margin & Liquidation Risk", "Haircuts, margin models, liquidation waterfalls and stress gaps"),
    ("C05", "Payments & Cash Movement Governance", "Payment lifecycle controls and sanctions screening design; no payment execution"),
    ("C06", "Financial Crime & Fraud Intelligence", "Fraud patterns, market abuse typologies, AML/KYC control requirements"),
    ("C07", "Client Protection & Conduct Risk", "Disclosure, complaints, suitability boundaries and fair-treatment controls"),
    ("C08", "Product Governance & Lifecycle", "Product approval, changes, suspension, expiry and retirement"),
    ("C09", "Vendor & Third-Party Risk", "Provider due diligence, service dependencies, concentration and exit plans"),
    ("C10", "Operational Resilience & Continuity", "Backups, recovery objectives, incident command and disaster recovery tests"),
    ("C11", "Privacy & Data Rights", "Purpose limitation, retention, access controls and data-subject workflows"),
    ("C12", "Model Risk & Independent Validation", "Model inventory, validation, drift, calibration and retirement"),
    ("C13", "Accounting Policy & Financial Control", "Accounting mappings, reconciliations and accountant-reviewed policy boundaries"),
    ("C14", "Tax & Regulatory Change Intelligence", "Jurisdiction-aware change tracking and qualified-professional escalation"),
    ("C15", "Disclosure & Investor Communications", "Versioned, evidence-backed reporting and approval before publication"),
    ("C16", "Complaints, Disputes & Redress Research", "Case taxonomy, escalation, root-cause analysis and resolution tracking"),
    ("C17", "Market Data Licensing & Entitlements", "Data rights, redistribution limits, provider quotas and entitlement enforcement"),
    ("C18", "Security Operations & Threat Intelligence", "Threat detection, secrets policy, incident response and access reviews"),
    ("C19", "Business Continuity & Capacity Engineering", "Capacity planning, dependency mapping, degradation and recovery drills"),
    ("C20", "Independent Quality Assurance", "Cross-system test strategy, release evidence and regression audit"),
)

OPERATING_PRINCIPLES = (
    "research_and_simulation_first",
    "no_public_exchange_or_broker_claim_without_licensing_and_legal_review",
    "no_client_asset_custody_or_real_money_settlement",
    "no_payment_or_withdrawal_execution",
    "no_live_orders_without_separate_approved_execution_architecture",
    "independent_risk_and_audit_veto_is_unoverridable",
    "point_in_time_data_and_source_provenance_required",
    "unknown_is_not_pass",
    "no_unapproved_paid_provider_or_external_hosting",
    "all_models_require_independent_validation_and_drift_monitoring",
)


def validate_ecosystem(institutions: Iterable[Institution] = INSTITUTIONS,
                       halls: Iterable[MarketHallSpec] = MARKET_HALLS) -> tuple[str, ...]:
    institutions, halls = tuple(institutions), tuple(halls)
    errors = []
    inst_ids = [x.institution_id for x in institutions]
    if len(inst_ids) != len(set(inst_ids)):
        errors.append("duplicate_institution_id")
    if set(inst_ids) != set(InstitutionId):
        errors.append("seven_institutions_required")
    for item in institutions:
        if not item.mandate or not item.units or not item.outputs or not item.prohibited:
            errors.append(f"{item.institution_id.value}:incomplete_charter")
        if len(item.units) != len(set(item.units)):
            errors.append(f"{item.institution_id.value}:duplicate_unit")
    hall_ids = [x.hall_id for x in halls]
    if len(hall_ids) != len(set(hall_ids)):
        errors.append("duplicate_market_hall_id")
    if set(hall_ids) != {f"H{i:02d}" for i in range(1, 13)}:
        errors.append("twelve_market_halls_required")
    for hall in halls:
        if not hall.scope or not hall.required_identity_fields or not hall.special_risks:
            errors.append(f"{hall.hall_id}:incomplete_market_contract")
    cap_ids = [x[0] for x in CONTROL_CAPABILITIES]
    if len(cap_ids) != len(set(cap_ids)) or len(cap_ids) != 20:
        errors.append("twenty_cross_cutting_controls_required")
    if len(OPERATING_PRINCIPLES) != len(set(OPERATING_PRINCIPLES)):
        errors.append("duplicate_operating_principle")
    return tuple(sorted(set(errors)))
