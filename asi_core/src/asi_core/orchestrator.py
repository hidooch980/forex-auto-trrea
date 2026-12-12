"""Proposal-only coordinator primitives."""
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class SpecialistProposal:
    specialist: str
    summary: str
    evidence_ids: tuple[str, ...] = ()
    uncertainty: str = "unspecified"
    disposition: str = "proposal"

    def __post_init__(self) -> None:
        if not isinstance(self.specialist, str) or not self.specialist.strip() or len(self.specialist) > 128:
            raise ValueError("specialist must be non-empty and bounded")
        if not isinstance(self.summary, str) or not self.summary.strip() or len(self.summary) > 2000:
            raise ValueError("summary must be non-empty and bounded")
        if not isinstance(self.evidence_ids, tuple) or len(self.evidence_ids) > 128:
            raise TypeError("evidence_ids must be a bounded immutable tuple")
        if any(not isinstance(value, str) or not value.strip() or len(value) > 256
               for value in self.evidence_ids):
            raise ValueError("evidence references must be non-empty bounded strings")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("duplicate evidence references are not allowed")
        for name in ("uncertainty", "disposition"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 128:
                raise ValueError(f"{name} must be non-empty bounded text")


def combine_proposals(proposals: Iterable[SpecialistProposal]) -> dict:
    """Collect specialist proposals without inventing consensus or granting authority."""
    items = tuple(proposals)
    if any(not isinstance(item, SpecialistProposal) for item in items):
        raise TypeError("all proposals must be SpecialistProposal instances")
    if not items:
        return {
            "status": "insufficient_evidence",
            "proposals": [],
            "consensus": False,
            "execution_authorized": False,
        }
    return {
        "status": "proposal_review",
        "proposals": [
            {
                "specialist": p.specialist,
                "summary": p.summary,
                "evidence_ids": list(p.evidence_ids),
                "uncertainty": p.uncertainty,
                "disposition": p.disposition,
            }
            for p in items
        ],
        "consensus": False,
        "execution_authorized": False,
    }
