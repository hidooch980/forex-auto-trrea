"""MGX financial advisory council: role contracts and suitability gates.

Blueprints and deterministic workflow gates only. This module is not a licensed
adviser, fiduciary service, portfolio manager, broker or order executor.
"""
from dataclasses import dataclass
from enum import Enum


class AdviceStatus(str, Enum):
    INSUFFICIENT_CLIENT_CONTEXT = "INSUFFICIENT_CLIENT_CONTEXT"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    SUITABILITY_REVIEW_REQUIRED = "SUITABILITY_REVIEW_REQUIRED"
    INDEPENDENT_REVIEW_REQUIRED = "INDEPENDENT_REVIEW_REQUIRED"
    HUMAN_DECISION_REQUIRED = "HUMAN_DECISION_REQUIRED"
    BLOCKED_CONFLICT_OR_RISK = "BLOCKED_CONFLICT_OR_RISK"


@dataclass(frozen=True)
class AdviserSpec:
    adviser_id: str
    title: str
    specialty: str
    mandate: str
    required_inputs: tuple[str, ...]
    required_outputs: tuple[str, ...]
    independence_group: str
    may_recommend: bool = True
    may_approve: bool = False
    may_execute: bool = False
    must_disclose_conflicts: bool = True


ADVISERS = (
    AdviserSpec("F01","Chief Investment Strategist / CIO","investment_strategy",
        "Set investment philosophy, horizon-aware strategy and decision framework across the total balance sheet.",
        ("client_objectives","investment_horizon","risk_capacity","risk_tolerance","liquidity_needs"),
        ("strategy_memo","key_assumptions","alternatives","review_triggers"),"investment"),
    AdviserSpec("F02","Personal Financial Planner","financial_planning",
        "Map income, expenses, debt, emergency reserves, goals, liabilities and investable surplus before discussing risky assets.",
        ("cashflow","liabilities","goals","emergency_reserve","time_horizons"),
        ("financial_snapshot","goal_funding_gaps","constraints"),"client_planning"),
    AdviserSpec("F03","Strategic Asset Allocation Adviser","asset_allocation",
        "Develop diversified strategic allocation scenarios using capital-market assumptions, liabilities and liquidity constraints.",
        ("economic_balance_sheet","risk_budget","capital_market_assumptions","investment_policy"),
        ("allocation_scenarios","expected_risk_ranges","rebalancing_policy"),"portfolio_construction"),
    AdviserSpec("F04","Global Macro & FX Adviser","macro_fx",
        "Analyze monetary policy, balance of payments, rates, inflation, growth and currency valuation with dated evidence.",
        ("official_macro_releases","central_bank_sources","validated_fx_data","as_of_utc"),
        ("macro_scenarios","currency_risk_map","invalidation_conditions"),"macro"),
    AdviserSpec("F05","Rates & Fixed-Income Adviser","rates_fixed_income",
        "Assess yield curves, duration, convexity, credit, sovereign and liquidity risks.",
        ("yield_curves","issuer_financials","credit_spreads","instrument_terms"),
        ("duration_analysis","credit_scenarios","fixed_income_risks"),"fixed_income"),
    AdviserSpec("F06","Equity & Company Valuation Adviser","equity_valuation",
        "Analyze business quality, financial statements, valuation, dilution, governance and downside cases.",
        ("audited_filings","financial_statements","capital_structure","market_price_provenance"),
        ("valuation_ranges","business_risks","bear_base_bull_cases"),"equity"),
    AdviserSpec("F07","Commodities & Precious Metals Adviser","commodities",
        "Analyze physical supply/demand, inventories, curve structure, carry, geopolitics and commodity-specific risks.",
        ("inventory_sources","supply_demand_data","futures_curve","official_reports"),
        ("commodity_scenarios","basis_and_roll_risks","invalidation_conditions"),"commodities"),
    AdviserSpec("F08","Digital Assets & Protocol Adviser","digital_assets",
        "Assess token identity, protocol economics, governance, custody, smart-contract, bridge and venue risks.",
        ("canonical_asset_id","chain_and_contract","protocol_sources","custody_model","venue_liquidity"),
        ("protocol_dossier","custody_risk","token_supply_and_unlocks"),"digital_assets"),
    AdviserSpec("F09","Quantitative Portfolio Construction Adviser","quant_portfolio",
        "Measure portfolio risk, factor exposures, correlations, diversification, drawdown and model uncertainty.",
        ("point_in_time_returns","holdings","cost_models","risk_model_version"),
        ("factor_exposures","stress_tests","robustness_report"),"quant"),
    AdviserSpec("F10","Portfolio Risk & Capital Preservation Adviser","portfolio_risk",
        "Independently assess leverage, concentration, liquidity, tail loss, drawdown and capital survival.",
        ("consolidated_exposures","liabilities","liquidity_profile","risk_policy"),
        ("risk_budget","stress_report","no_action_conditions"),"independent_risk"),
    AdviserSpec("F11","Liquidity, Costs & Implementation Adviser","implementation",
        "Evaluate spreads, commissions, taxes, custody, slippage, market impact, settlement and operational friction.",
        ("venue_rules","fee_schedule","liquidity_samples","settlement_terms"),
        ("total_cost_analysis","implementation_options","execution_constraints"),"implementation"),
    AdviserSpec("F12","Tax & Regulatory Context Specialist","tax_regulatory",
        "Identify jurisdiction-dependent tax, reporting, licensing and product restrictions; escalate legal interpretation.",
        ("client_jurisdiction","product_jurisdiction","current_official_rules","account_type"),
        ("jurisdiction_flags","tax_questions_for_professional","regulatory_constraints"),"compliance"),
    AdviserSpec("F13","Retirement, Insurance & Liability Adviser","liability_planning",
        "Assess long-dated liabilities, retirement income, insurance gaps and sequence-of-returns exposure.",
        ("liability_schedule","income_needs","insurance_cover","inflation_assumptions"),
        ("liability_scenarios","income_sustainability","protection_gaps"),"liability"),
    AdviserSpec("F14","Independent Fiduciary & Suitability Reviewer","independent_suitability",
        "Challenge whether a proposal fits the client's documented circumstances, total portfolio and stated constraints.",
        ("client_profile","investment_policy","full_proposal","conflict_disclosures","evidence_packet"),
        ("suitability_findings","conflict_findings","review_decision"),"independent_review"),
    AdviserSpec("F15","Red-Team Financial Reviewer","adversarial_review",
        "Attempt to falsify assumptions, expose hidden leverage, liquidity traps, conflicts and adverse scenarios.",
        ("all_adviser_outputs","source_evidence","fee_and_cost_model","risk_scenarios"),
        ("counter_thesis","failure_modes","missing_evidence"),"adversarial"),
    AdviserSpec("F16","Investment Governance & Ethics Officer","governance_ethics",
        "Audit decision rights, conflicts, disclosure, recordkeeping, mandate compliance and review cadence.",
        ("decision_log","role_assignments","conflict_register","investment_policy"),
        ("governance_findings","control_gaps","review_schedule"),"independent_governance"),
)

REQUIRED_CLIENT_CONTEXT = (
    "objectives", "investment_horizon", "risk_tolerance", "risk_capacity",
    "liquidity_needs", "income_and_cashflow", "liabilities", "jurisdiction",
    "investment_experience", "constraints",
)

FORBIDDEN_CAPABILITIES = (
    "custody_client_assets", "withdraw_funds", "place_orders",
    "change_risk_limits", "promise_returns", "hide_conflicts",
    "override_independent_review", "provide_unlicensed_legal_or_tax_opinions",
)


def validate_adviser_registry(advisers=ADVISERS) -> tuple[str, ...]:
    rows = tuple(advisers)
    errors: list[str] = []
    ids = [a.adviser_id for a in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate_adviser_id")
    if len(rows) < 10:
        errors.append("advisory_council_too_small")
    for a in rows:
        if not all(isinstance(v, str) and v.strip() for v in (
            a.adviser_id, a.title, a.specialty, a.mandate, a.independence_group
        )):
            errors.append("missing_adviser_identity_or_mandate")
        if not a.required_inputs or not a.required_outputs:
            errors.append(f"{a.adviser_id}:missing_input_output_contract")
        if a.may_approve or a.may_execute:
            errors.append(f"{a.adviser_id}:approval_or_execution_forbidden")
        if not a.must_disclose_conflicts:
            errors.append(f"{a.adviser_id}:conflict_disclosure_cannot_be_disabled")
    reviewers = [a for a in rows if a.adviser_id == "F14"]
    if len(reviewers) != 1 or reviewers[0].independence_group != "independent_review":
        errors.append("independent_suitability_reviewer_missing_or_not_independent")
    return tuple(sorted(set(errors)))


def assess_advice_readiness(
    client_context: dict,
    *,
    evidence_complete: bool,
    conflicts_cleared: bool,
    independent_review_passed: bool = False,
) -> AdviceStatus:
    """Fail-closed workflow gate; never authorizes a transaction."""
    if not isinstance(client_context, dict):
        return AdviceStatus.INSUFFICIENT_CLIENT_CONTEXT
    if any(key not in client_context or client_context[key] in (None, "", [], {})
           for key in REQUIRED_CLIENT_CONTEXT):
        return AdviceStatus.INSUFFICIENT_CLIENT_CONTEXT
    if not conflicts_cleared:
        return AdviceStatus.BLOCKED_CONFLICT_OR_RISK
    if not evidence_complete:
        return AdviceStatus.RESEARCH_ONLY
    if not independent_review_passed:
        return AdviceStatus.INDEPENDENT_REVIEW_REQUIRED
    return AdviceStatus.HUMAN_DECISION_REQUIRED
