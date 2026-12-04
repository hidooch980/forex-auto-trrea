"""MGX asset-council lifecycle and role-separation contracts."""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class CouncilState(str, Enum):
    DRAFT = "DRAFT"
    ASSEMBLING = "ASSEMBLING"
    ACTIVE_FOR_RESEARCH = "ACTIVE_FOR_RESEARCH"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    SUSPENDED = "SUSPENDED"
    CLOSED = "CLOSED"


TRANSITIONS = {
    CouncilState.DRAFT: {CouncilState.ASSEMBLING, CouncilState.CLOSED},
    CouncilState.ASSEMBLING: {CouncilState.ACTIVE_FOR_RESEARCH, CouncilState.SUSPENDED, CouncilState.CLOSED},
    CouncilState.ACTIVE_FOR_RESEARCH: {CouncilState.REVIEW_REQUIRED, CouncilState.SUSPENDED, CouncilState.CLOSED},
    CouncilState.REVIEW_REQUIRED: {CouncilState.ACTIVE_FOR_RESEARCH, CouncilState.SUSPENDED, CouncilState.CLOSED},
    CouncilState.SUSPENDED: {CouncilState.ASSEMBLING, CouncilState.REVIEW_REQUIRED, CouncilState.CLOSED},
    CouncilState.CLOSED: set(),
}

REQUIRED_FUNCTIONS = {
    "chair", "fundamental", "technical", "quant", "news",
    "liquidity", "independent_critic",
}


@dataclass(frozen=True)
class CouncilMember:
    member_id: str
    function: str
    identity_id: str
    independence_group: str


@dataclass(frozen=True)
class AssetCouncil:
    council_id: str
    hall_id: str
    asset_id: str
    state: CouncilState
    members: tuple[CouncilMember, ...]
    reviewer_identity_id: str
    veto_identity_id: str


def validate_council(council: AssetCouncil) -> tuple[str, ...]:
    errors = []
    if not council.council_id or not council.asset_id or not council.hall_id:
        errors.append("missing_council_scope")
    member_ids = [m.member_id for m in council.members]
    identity_ids = [m.identity_id for m in council.members]
    if len(member_ids) != len(set(member_ids)):
        errors.append("duplicate_member_id")
    if len(identity_ids) != len(set(identity_ids)):
        errors.append("shared_identity_across_member_roles")
    functions = {m.function for m in council.members}
    missing = REQUIRED_FUNCTIONS - functions
    if missing:
        errors.extend(f"missing_function:{name}" for name in sorted(missing))
    if not council.reviewer_identity_id or council.reviewer_identity_id in identity_ids:
        errors.append("reviewer_must_be_separate_identity")
    if not council.veto_identity_id or council.veto_identity_id in identity_ids:
        errors.append("veto_officer_must_be_separate_identity")
    if council.reviewer_identity_id == council.veto_identity_id:
        errors.append("reviewer_and_veto_must_be_separate")
    if council.state == CouncilState.ACTIVE_FOR_RESEARCH and errors:
        errors.append("active_council_has_invalid_composition")
    return tuple(sorted(set(errors)))


def transition_council(council: AssetCouncil, target: CouncilState) -> AssetCouncil:
    if target not in TRANSITIONS[council.state]:
        raise ValueError(f"invalid_council_transition:{council.state.value}->{target.value}")
    updated = AssetCouncil(council.council_id, council.hall_id, council.asset_id,
                           target, council.members, council.reviewer_identity_id,
                           council.veto_identity_id)
    if target == CouncilState.ACTIVE_FOR_RESEARCH:
        errors = validate_council(updated)
        if errors:
            raise ValueError("council_composition_invalid:" + ",".join(errors))
    return updated


def validate_council_registry(councils: Iterable[AssetCouncil]) -> tuple[str, ...]:
    rows = tuple(councils)
    ids = [c.council_id for c in rows]
    errors = []
    if len(ids) != len(set(ids)):
        errors.append("duplicate_council_id")
    for council in rows:
        errors.extend(f"{council.council_id}:{error}" for error in validate_council(council))
    return tuple(sorted(set(errors)))
