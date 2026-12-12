"""Independent review protocol; disagreement is preserved and authority is never granted."""
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class ReviewOpinion:
    reviewer_id: str
    independence_group: str
    claim_id: str
    position: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CouncilResult:
    claim_id: str
    status: str
    reviewers: tuple[str, ...]
    accepted_evidence_ids: tuple[str, ...]
    excluded_evidence_ids: tuple[str, ...]
    limitations: tuple[str, ...]
    execution_authorized: bool = False


POSITIONS = frozenset({"SUPPORT", "CHALLENGE", "ABSTAIN"})
STATUSES = frozenset({
    "INSUFFICIENT_REVIEW", "INSUFFICIENT_EVIDENCE", "CONFLICTED",
    "CHALLENGED", "UNANIMOUS_SUPPORT_REQUIRES_EXTERNAL_REVIEW",
})


def review_claim(
    opinions: Iterable[ReviewOpinion],
    *,
    available_evidence_ids: set[str],
    min_independent_reviewers: int = 2,
) -> CouncilResult:
    """Summarize independent opinions; even unanimous support is not execution approval."""
    if (not isinstance(min_independent_reviewers, int)
            or isinstance(min_independent_reviewers, bool)
            or min_independent_reviewers < 2):
        raise ValueError("min_independent_reviewers must be an integer of at least two")
    if not isinstance(available_evidence_ids, (set, frozenset)):
        raise TypeError("available_evidence_ids must be a set or frozenset")
    if any(not isinstance(item, str) or not item.strip()
           for item in available_evidence_ids):
        raise ValueError("available evidence IDs must be non-empty strings")
    if isinstance(opinions, (str, bytes)):
        raise TypeError("opinions must be an iterable of ReviewOpinion instances")
    items = tuple(opinions)
    if any(not isinstance(item, ReviewOpinion) for item in items):
        raise TypeError("all opinions must be ReviewOpinion instances")
    if len(items) > 32:
        raise ValueError("council review is limited to 32 reviewers")
    if not items:
        return CouncilResult(
            "", "INSUFFICIENT_REVIEW", (), (), (),
            ("No independent opinions were supplied.",),
        )
    for item in items:
        for name in ("reviewer_id", "independence_group", "claim_id", "position"):
            value = getattr(item, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 128:
                raise ValueError(f"{name} must be non-empty bounded text")
        if not isinstance(item.evidence_ids, tuple):
            raise TypeError("evidence_ids must be an immutable tuple")
        if (len(item.evidence_ids) > 128
                or any(not isinstance(value, str) or not value.strip() or len(value) > 256
                       for value in item.evidence_ids)):
            raise ValueError("evidence references must be non-empty bounded strings")
        if len(set(item.evidence_ids)) != len(item.evidence_ids):
            raise ValueError("duplicate evidence references are not allowed")
    claim_ids = {item.claim_id for item in items}
    if len(claim_ids) != 1:
        raise ValueError("all opinions must address one claim_id")
    reviewers = [item.reviewer_id for item in items]
    groups = [item.independence_group for item in items]
    if len(set(reviewers)) != len(reviewers):
        raise ValueError("duplicate reviewer")
    if len(set(groups)) != len(groups):
        raise ValueError("reviewers must belong to distinct independence groups")
    if any(item.position not in POSITIONS for item in items):
        raise ValueError("unsupported review position")
    if any(not item.evidence_ids for item in items if item.position != "ABSTAIN"):
        raise ValueError("non-abstaining opinions require evidence references")

    accepted = sorted({
        evidence_id
        for item in items if item.position != "ABSTAIN"
        for evidence_id in item.evidence_ids
        if evidence_id in available_evidence_ids
    })
    excluded = sorted({
        evidence_id
        for item in items if item.position != "ABSTAIN"
        for evidence_id in item.evidence_ids
        if evidence_id not in available_evidence_ids
    })
    positions = {item.position for item in items}
    limitations = ["Council review is advisory and never authorizes execution."]
    if len(items) < min_independent_reviewers:
        status = "INSUFFICIENT_REVIEW"
        limitations.append("Minimum independent reviewer count was not met.")
    elif excluded:
        status = "INSUFFICIENT_EVIDENCE"
        limitations.append("One or more cited evidence references are unavailable.")
    elif "CHALLENGE" in positions and "SUPPORT" in positions:
        status = "CONFLICTED"
        limitations.append("Independent reviewers disagree; no majority override is applied.")
    elif "CHALLENGE" in positions:
        status = "CHALLENGED"
    elif "ABSTAIN" in positions:
        status = "INSUFFICIENT_REVIEW"
        limitations.append("At least one reviewer abstained.")
    elif len(accepted) == 0:
        status = "INSUFFICIENT_EVIDENCE"
        limitations.append("No cited evidence was available.")
    else:
        status = "UNANIMOUS_SUPPORT_REQUIRES_EXTERNAL_REVIEW"
        limitations.append("Unanimity is not proof and requires a separate authorized review.")
    return CouncilResult(
        next(iter(claim_ids)), status, tuple(sorted(reviewers)),
        tuple(accepted), tuple(excluded), tuple(limitations), False,
    )
