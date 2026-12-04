"""MGX TITAN scalable research network contracts.

Blueprints describe role capacity and routing. They do not spawn agents,
fetch live prices, create market facts, or authorize trading.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


DEPARTMENTS = tuple(f"D{i:02d}" for i in range(1, 13))
ROLE_TYPES = (
    ("lead", "Accountable research lead"),
    ("specialist", "Domain specialist analyst"),
    ("evidence", "Evidence and data-quality reviewer"),
)

@dataclass(frozen=True)
class AgentRoleBlueprint:
    role_id: str
    department_id: str
    role_type: str
    mandate: str
    prohibited_actions: tuple[str, ...] = (
        "invent_market_data", "approve_live_orders", "change_risk_policy",
        "override_independent_veto",
    )


AGENT_ROLE_BLUEPRINTS = tuple(
    AgentRoleBlueprint(
        role_id=f"A-{department}-{role_type}",
        department_id=department,
        role_type=role_type,
        mandate=f"{description} for department {department}.",
    )
    for department in DEPARTMENTS
    for role_type, description in ROLE_TYPES
)

INSTRUMENT_COUNCIL_SEATS = (
    "council_chair",
    "macro_fundamental_or_protocol",
    "technical_market_structure",
    "quant_statistics",
    "news_event_verification",
    "liquidity_execution",
    "intermarket_currency_strength",
    "sentiment_positioning",
    "model_validation",
    "adversarial_critic",
    "independent_evidence_reviewer",
)

DEBATE_ROLES = ("bull", "bear", "adversarial_critic", "independent_judge")
SHARED_COUNCILS = (
    "GLOBAL_MACRO",
    "CENTRAL_BANKS",
    "CURRENCY_STRENGTH",
    "CROSS_MARKET",
    "LIQUIDITY_EXECUTION",
    "PORTFOLIO_RISK",
    "BROKER_COUNTERPARTY",
    "NEWS_EVENT_VERIFICATION",
    "QUANT_MODEL_VALIDATION",
    "CYBER_SECURITY_AUDIT",
)


@dataclass(frozen=True)
class CouncilAssignment:
    council_id: str
    scope_type: str
    scope_id: str
    seats: tuple[str, ...]


def _canonical_id(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("identifier_must_be_text")
    normalized = re.sub(r"[^A-Z0-9._:-]+", "", value.strip().upper())
    if not normalized or len(normalized) > 96:
        raise ValueError("invalid_canonical_identifier")
    return normalized


def build_research_network(
    *,
    currencies: Iterable[str],
    instruments: Iterable[tuple[str, str]],
) -> tuple[CouncilAssignment, ...]:
    """Build scoped currency and instrument councils from verified registry IDs.

    Instruments are (canonical_instrument_id, asset_class). The caller must
    source these IDs from a validated registry; this function never discovers
    symbols or assumes that a broker lists an instrument.
    """
    currency_ids = tuple(sorted({_canonical_id(x) for x in currencies}))
    if any(not re.fullmatch(r"[A-Z]{3}", currency) for currency in currency_ids):
        raise ValueError("currency_ids_must_be_three_letter_codes")
    instrument_rows = tuple(sorted({
        (_canonical_id(instrument_id), _canonical_id(asset_class))
        for instrument_id, asset_class in instruments
    }))
    assignments = [
        CouncilAssignment(f"CCY:{currency}", "currency", currency, INSTRUMENT_COUNCIL_SEATS)
        for currency in currency_ids
    ]
    assignments.extend(
        CouncilAssignment(f"ASSET:{asset_class}:{instrument_id}", "instrument",
                          instrument_id, INSTRUMENT_COUNCIL_SEATS)
        for instrument_id, asset_class in instrument_rows
    )
    assignments.extend(
        CouncilAssignment(f"SHARED:{name}", "shared", name, INSTRUMENT_COUNCIL_SEATS)
        for name in SHARED_COUNCILS
    )
    ids = [item.council_id for item in assignments]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate_council_assignment")
    return tuple(assignments)


def network_capacity_summary(assignments: Iterable[CouncilAssignment]) -> dict[str, int]:
    rows = tuple(assignments)
    currency_count = sum(item.scope_type == "currency" for item in rows)
    instrument_count = sum(item.scope_type == "instrument" for item in rows)
    shared_count = sum(item.scope_type == "shared" for item in rows)
    council_count = len(rows)
    return {
        "agent_role_blueprints": len(AGENT_ROLE_BLUEPRINTS),
        "currency_councils": currency_count,
        "instrument_councils": instrument_count,
        "shared_councils": shared_count,
        "total_council_assignments": council_count,
        "instrument_council_seats": len(INSTRUMENT_COUNCIL_SEATS),
        "council_seat_slots": council_count * len(INSTRUMENT_COUNCIL_SEATS),
        "debate_roles_per_run": len(DEBATE_ROLES),
        "potential_role_slots": (
            len(AGENT_ROLE_BLUEPRINTS)
            + council_count * len(INSTRUMENT_COUNCIL_SEATS)
            + len(DEBATE_ROLES)
        ),
    }
