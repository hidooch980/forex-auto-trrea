"""Five-agent research council gate; never an order authorization layer.

The council validates specialist evidence and produces a research disposition.
It deliberately has no broker, EA, execution, or order-submission interface.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from .contracts import AgentOutput, validate_agent_output


REQUIRED_SPECIALISTS = frozenset({
    "market_data_sentinel",  # Watchdog
    "independent_critic",    # Skeptic
    "technical_structure",   # Chart
    "market_sentiment",      # Sentiment
    "news_intelligence",     # News
})


@dataclass(frozen=True)
class CouncilAssessment:
    status: str
    disposition: str
    specialist_ids: tuple[str, ...]
    outputs: tuple[AgentOutput, ...]
    unresolved_flags: tuple[str, ...]
    execution_allowed: bool = False
    command: None = None
    provenance_status: str = "UNVERIFIED_CALLER_SUPPLIED"


def assess_specialist_council(
    payloads: Sequence[Mapping[str, Any]],
    *,
    expected_scope: str,
    as_of: datetime,
    now: datetime | None = None,
    max_age_seconds: float = 900.0,
) -> CouncilAssessment:
    """Require all five fresh, provenance-bearing specialist outputs.

    Missing roles, duplicate roles, scope/time disagreement, invalid source
    quality, or opposing directional views fail closed to WAIT / NO_TRADE.
    A valid council remains research-only and awaits human review.
    """
    if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("council_as_of_must_be_timezone_aware")
    if not isinstance(expected_scope, str) or not expected_scope.strip():
        raise ValueError("council_scope_required")

    flags: list[str] = []
    validated: list[AgentOutput] = []
    seen: set[str] = set()
    for payload in payloads:
        try:
            output = validate_agent_output(
                payload, now=now, max_age_seconds=max_age_seconds
            )
        except (TypeError, ValueError) as exc:
            flags.append(f"invalid_agent_output:{type(exc).__name__}")
            continue
        if output.agent_id not in REQUIRED_SPECIALISTS:
            flags.append(f"unexpected_specialist:{output.agent_id}")
            continue
        if output.agent_id in seen:
            flags.append(f"duplicate_specialist:{output.agent_id}")
            continue
        seen.add(output.agent_id)
        if output.scope != expected_scope:
            flags.append(f"scope_mismatch:{output.agent_id}")
        if output.as_of != as_of.astimezone(timezone.utc):
            flags.append(f"asof_mismatch:{output.agent_id}")
        validated.append(output)

    missing = sorted(REQUIRED_SPECIALISTS - seen)
    flags.extend(f"missing_specialist:{agent_id}" for agent_id in missing)

    skeptic = next((item for item in validated if item.agent_id == "independent_critic"), None)
    if skeptic is not None and not skeptic.invalidations:
        flags.append("skeptic_invalidation_review_missing")

    directional = {
        item.stance for item in validated
        if item.stance in {"bullish", "bearish"}
    }
    if directional == {"bullish", "bearish"}:
        flags.append("specialist_directional_conflict")

    if flags:
        status, disposition = "NO_TRADE", "WAIT / NO_TRADE"
    else:
        status, disposition = "WAIT_HUMAN_REVIEW", "RESEARCH_ONLY_HUMAN_REVIEW"

    return CouncilAssessment(
        status=status,
        disposition=disposition,
        specialist_ids=tuple(sorted(seen)),
        outputs=tuple(sorted(validated, key=lambda item: item.agent_id)),
        unresolved_flags=tuple(sorted(set(flags))),
        execution_allowed=False,
        command=None,
        provenance_status="UNVERIFIED_CALLER_SUPPLIED",
    )
