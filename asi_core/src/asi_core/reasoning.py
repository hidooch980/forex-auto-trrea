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
    if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be a timezone-aware datetime")
    if (not isinstance(max_age_seconds, int) or isinstance(max_age_seconds, bool)
            or max_age_seconds < 0):
        raise ValueError("max_age_seconds must be a non-negative integer")
    if not isinstance(evidence, Mapping):
        raise TypeError("evidence must be a mapping of IDs to EvidenceRecord values")
    for evidence_id, record in evidence.items():
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ValueError("evidence mapping keys must be non-empty strings")
        if not isinstance(record, EvidenceRecord) or record.evidence_id != evidence_id:
            raise ValueError("evidence mapping entries must match their EvidenceRecord IDs")
    results = []
    seen = set()
    for hypothesis in hypotheses:
        if not isinstance(hypothesis, Hypothesis):
            raise TypeError("all hypotheses must be Hypothesis instances")
        if (not isinstance(hypothesis.hypothesis_id, str) or not hypothesis.hypothesis_id.strip()
                or not isinstance(hypothesis.statement, str) or not hypothesis.statement.strip()):
            raise ValueError("hypothesis id and statement are required")
        if hypothesis.hypothesis_id in seen:
            raise ValueError("duplicate hypothesis id")
        seen.add(hypothesis.hypothesis_id)
        if not isinstance(hypothesis.evidence_ids, tuple) or not isinstance(hypothesis.assumptions, tuple):
            raise TypeError("hypothesis evidence_ids and assumptions must be immutable tuples")
        if any(not isinstance(value, str) or not value.strip()
               for value in hypothesis.evidence_ids + hypothesis.assumptions):
            raise ValueError("hypothesis references and assumptions must be non-empty strings")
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
