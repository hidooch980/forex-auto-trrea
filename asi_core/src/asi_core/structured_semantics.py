"""Deterministic structured-semantic constraints over evidence-backed assertions.

This is not a natural-language model and does not establish truth. It detects
logical incompatibilities only when callers provide normalized typed assertions,
single-valued semantics, explicit validity windows, and traceable evidence.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Mapping

from .evidence import EvidenceLabel, EvidenceRecord


_OPERATORS = frozenset({"EQ", "NE", "GT", "GTE", "LT", "LTE"})
_NUMERIC_OPERATORS = frozenset({"GT", "GTE", "LT", "LTE"})


@dataclass(frozen=True)
class SemanticAssertion:
    assertion_id: str
    subject: str
    predicate: str
    operator: str
    value: str
    source_id: str
    evidence_ids: tuple[str, ...]
    valid_from: str
    valid_until: str | None = None
    exclusive: bool = True


@dataclass(frozen=True)
class SemanticConflict:
    left_assertion_id: str
    right_assertion_id: str
    reason: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class SemanticAssertionAssessment:
    assertion_id: str
    status: str
    usable_evidence_ids: tuple[str, ...]
    excluded_evidence: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SemanticAssessmentReport:
    assessments: tuple[SemanticAssertionAssessment, ...]
    conflicts: tuple[SemanticConflict, ...]
    limitations: tuple[str, ...]


def _time(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError(f"{field} must be a bounded ISO-8601 timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _decimal(value: str):
    try:
        result = Decimal(value)
        if not result.is_finite():
            return None
        return result
    except (InvalidOperation, TypeError, ValueError):
        return None


def _validate(assertion: SemanticAssertion) -> tuple[str, str, datetime, datetime | None]:
    if not isinstance(assertion, SemanticAssertion):
        raise TypeError("all assertions must be SemanticAssertion instances")
    for field, limit in (
        ("assertion_id", 128), ("subject", 128), ("predicate", 128),
        ("value", 256), ("source_id", 128),
    ):
        value = getattr(assertion, field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{field} must be non-empty bounded text")
    if assertion.operator not in _OPERATORS:
        raise ValueError("unsupported semantic assertion operator")
    if not isinstance(assertion.exclusive, bool):
        raise TypeError("exclusive must be boolean")
    if not isinstance(assertion.evidence_ids, tuple) or not assertion.evidence_ids:
        raise ValueError("evidence_ids must be a non-empty immutable tuple")
    if (len(assertion.evidence_ids) > 32
            or any(not isinstance(item, str) or not item.strip() or len(item) > 256
                   for item in assertion.evidence_ids)
            or len(set(assertion.evidence_ids)) != len(assertion.evidence_ids)):
        raise ValueError("evidence_ids must be unique bounded strings")
    if assertion.operator in _NUMERIC_OPERATORS and _decimal(assertion.value) is None:
        raise ValueError("numeric comparison operators require a finite decimal value")
    start = _time(assertion.valid_from, "valid_from")
    end = _time(assertion.valid_until, "valid_until") if assertion.valid_until is not None else None
    if end is not None and end <= start:
        raise ValueError("valid_until must be later than valid_from")
    return " ".join(assertion.subject.casefold().split()), " ".join(assertion.predicate.casefold().split()), start, end


def _overlap(a_start, a_end, b_start, b_end) -> bool:
    earliest_end = min(x for x in (a_end, b_end) if x is not None) if a_end is not None or b_end is not None else None
    return earliest_end is None or max(a_start, b_start) < earliest_end


def _violates(operator: str, expected: Decimal, actual: Decimal) -> bool:
    if operator == "EQ":
        return actual == expected
    if operator == "NE":
        return actual != expected
    if operator == "GT":
        return actual > expected
    if operator == "GTE":
        return actual >= expected
    if operator == "LT":
        return actual < expected
    if operator == "LTE":
        return actual <= expected
    return False


def _conflict_reason(left: SemanticAssertion, right: SemanticAssertion):
    numeric_left = _decimal(left.value)
    numeric_right = _decimal(right.value)
    if left.operator in _NUMERIC_OPERATORS or right.operator in _NUMERIC_OPERATORS:
        if numeric_left is None or numeric_right is None:
            return None
        if left.operator == "EQ" and not _violates(right.operator, numeric_right, numeric_left):
            return "EQUALITY_VIOLATES_NUMERIC_CONSTRAINT"
        if right.operator == "EQ" and not _violates(left.operator, numeric_left, numeric_right):
            return "EQUALITY_VIOLATES_NUMERIC_CONSTRAINT"
        if left.operator == "NE" and right.operator == "EQ" and numeric_left == numeric_right:
            return "EQUALITY_VIOLATES_EXCLUSION"
        if right.operator == "NE" and left.operator == "EQ" and numeric_right == numeric_left:
            return "EQUALITY_VIOLATES_EXCLUSION"
        lower = []
        upper = []
        for assertion, number in ((left, numeric_left), (right, numeric_right)):
            if assertion.operator in {"GT", "GTE"}:
                lower.append((number, assertion.operator == "GTE"))
            elif assertion.operator in {"LT", "LTE"}:
                upper.append((number, assertion.operator == "LTE"))
        if lower and upper:
            strongest_lower = max(lower, key=lambda item: item[0])
            strongest_upper = min(upper, key=lambda item: item[0])
            if (strongest_lower[0] > strongest_upper[0]
                    or (strongest_lower[0] == strongest_upper[0]
                        and not (strongest_lower[1] and strongest_upper[1]))):
                return "EMPTY_NUMERIC_INTERVAL"
        return None
    left_value = " ".join(left.value.casefold().split())
    right_value = " ".join(right.value.casefold().split())
    if left.operator == "EQ" and right.operator == "EQ" and left.exclusive and right.exclusive:
        if numeric_left is not None and numeric_right is not None:
            unequal = numeric_left != numeric_right
        else:
            unequal = left_value != right_value
        if unequal:
            return "CONFLICTING_EXCLUSIVE_VALUES"
    if left.operator == "EQ" and right.operator == "NE" and left_value == right_value:
        return "EQUALITY_VIOLATES_EXCLUSION"
    if right.operator == "EQ" and left.operator == "NE" and right_value == left_value:
        return "EQUALITY_VIOLATES_EXCLUSION"
    return None


def assess_structured_semantics(
    assertions: tuple[SemanticAssertion, ...],
    evidence: Mapping[str, EvidenceRecord],
    *,
    as_of: datetime,
    max_age_seconds: int,
) -> SemanticAssessmentReport:
    """Find temporal logical conflicts among assertions with fresh evidence only."""
    if not isinstance(assertions, tuple) or len(assertions) > 512:
        raise ValueError("assertions must be an immutable tuple of at most 512 items")
    if not isinstance(evidence, Mapping):
        raise TypeError("evidence must be a mapping")
    if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if (not isinstance(max_age_seconds, int) or isinstance(max_age_seconds, bool)
            or max_age_seconds < 0):
        raise ValueError("max_age_seconds must be a non-negative integer")
    now = as_of.astimezone(timezone.utc)
    validated = []
    assessments = []
    seen = set()
    for assertion in assertions:
        subject, predicate, start, end = _validate(assertion)
        if assertion.assertion_id in seen:
            raise ValueError("duplicate assertion_id")
        seen.add(assertion.assertion_id)
        usable = []
        excluded = []
        if now < start or (end is not None and now >= end):
            assessments.append(SemanticAssertionAssessment(
                assertion.assertion_id, "OUTSIDE_VALIDITY_WINDOW", (), (),
            ))
            continue
        for evidence_id in assertion.evidence_ids:
            record = evidence.get(evidence_id)
            if not isinstance(record, EvidenceRecord) or record.evidence_id != evidence_id:
                excluded.append((evidence_id, "MISSING_OR_MISMATCHED"))
                continue
            freshness = record.freshness(as_of=now, max_age_seconds=max_age_seconds)
            if freshness != "FRESH":
                excluded.append((evidence_id, freshness))
            elif record.label not in (EvidenceLabel.OBSERVED, EvidenceLabel.DERIVED):
                excluded.append((evidence_id, record.label.value))
            else:
                usable.append(evidence_id)
        status = "EVIDENCE_AVAILABLE_NOT_PROOF" if usable and not excluded else (
            "PARTIAL_EVIDENCE" if usable else "INSUFFICIENT_EVIDENCE"
        )
        assessments.append(SemanticAssertionAssessment(
            assertion.assertion_id, status, tuple(usable), tuple(excluded),
        ))
        if usable:
            validated.append((assertion, subject, predicate, start, end, tuple(usable)))

    conflicts = []
    for index, left in enumerate(validated):
        for right in validated[index + 1:]:
            a, a_subject, a_predicate, a_start, a_end, a_evidence = left
            b, b_subject, b_predicate, b_start, b_end, b_evidence = right
            if (a_subject != b_subject or a_predicate != b_predicate
                    or not _overlap(a_start, a_end, b_start, b_end)):
                continue
            reason = _conflict_reason(a, b)
            if reason:
                conflicts.append(SemanticConflict(
                    a.assertion_id, b.assertion_id, reason,
                    tuple(sorted(set(a_evidence + b_evidence))),
                ))
    return SemanticAssessmentReport(
        tuple(assessments), tuple(conflicts),
        ("Structured constraints detect only explicitly modelled contradictions.",
         "Evidence availability is not proof; natural-language entailment and external ground truth are not evaluated."),
    )
