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


def combine_proposals(proposals: Iterable[SpecialistProposal]) -> dict:
    """Collect specialist proposals without inventing consensus or granting authority."""
    items = tuple(proposals)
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
