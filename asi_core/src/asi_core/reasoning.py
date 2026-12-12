"""Evidence-bounded hypothesis assessment; this module does not decide truth."""
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping

from .evidence import EvidenceLabel, EvidenceRecord


@dataclass(frozen=True)
class Hypothesis:
    hypothesis_id: str
    statement: str
    evidence_ids: tuple[str, ...]
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class HypothesisAssessment:
    hypothesis_id: str
    status: str
    usable_evidence_ids: tuple[str, ...]
    excluded_evidence: tuple[tuple[str, str], ...]
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]


def assess_hypotheses(
    hypotheses: Iterable[Hypothesis],
    evidence: Mapping[str, EvidenceRecord],
    *,
    as_of: datetime,
    max_age_seconds: int,
) -> tuple[HypothesisAssessment, ...]:
    """Assess evidence coverage and freshness without claiming a hypothesis is true."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    if max_age_seconds < 0:
        raise ValueError("max_age_seconds cannot be negative")
    results = []
    seen = set()
    for hypothesis in hypotheses:
        if not hypothesis.hypothesis_id.strip() or not hypothesis.statement.strip():
            raise ValueError("hypothesis id and statement are required")
        if hypothesis.hypothesis_id in seen:
            raise ValueError("duplicate hypothesis id")
        seen.add(hypothesis.hypothesis_id)
        if len(set(hypothesis.evidence_ids)) != len(hypothesis.evidence_ids):
            raise ValueError("duplicate evidence reference")
        usable = []
        excluded = []
        for evidence_id in hypothesis.evidence_ids:
            record = evidence.get(evidence_id)
            if record is None:
                excluded.append((evidence_id, "MISSING"))
                continue
            freshness = record.freshness(as_of=as_of, max_age_seconds=max_age_seconds)
            if freshness != "FRESH":
                excluded.append((evidence_id, freshness))
            elif record.label not in (EvidenceLabel.OBSERVED, EvidenceLabel.DERIVED):
                excluded.append((evidence_id, record.label.value))
            else:
                usable.append(evidence_id)
        if usable and not excluded:
            status = "EVIDENCE_AVAILABLE"
            limitations = ()
        elif usable:
            status = "PARTIAL_EVIDENCE"
            limitations = ("Some referenced evidence is missing, stale, future-dated, or non-factual.",)
        else:
            status = "INSUFFICIENT_EVIDENCE"
            limitations = ("No fresh observed or derived evidence is available.",)
        if usable:
            limitations += ("Evidence availability does not prove the hypothesis.",)
        if hypothesis.assumptions:
            limitations += ("Assumptions are unverified and are not counted as evidence.",)
        results.append(HypothesisAssessment(
            hypothesis.hypothesis_id, status, tuple(usable), tuple(excluded),
            tuple(hypothesis.assumptions), limitations,
        ))
    return tuple(results)
