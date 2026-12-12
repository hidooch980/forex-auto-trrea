"""Deterministic, evidence-bounded evaluation; metrics are not truth scores."""
from dataclasses import dataclass
from typing import Iterable, Mapping

from .evidence import EvidenceRecord
from .reasoning import Hypothesis, assess_hypotheses


EXPECTED_STATUSES = frozenset({
    "EVIDENCE_AVAILABLE", "PARTIAL_EVIDENCE", "INSUFFICIENT_EVIDENCE",
})


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    hypothesis: Hypothesis
    expected_status: str
    expected_usable_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CaseEvaluation:
    case_id: str
    passed: bool
    actual_status: str
    expected_status: str
    actual_usable_evidence_ids: tuple[str, ...]
    expected_usable_evidence_ids: tuple[str, ...]
    mismatches: tuple[str, ...]


@dataclass(frozen=True)
class EvaluationReport:
    suite_id: str
    case_results: tuple[CaseEvaluation, ...]
    passed_count: int
    failed_count: int
    pass_rate: float
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class RegressionReport:
    baseline_suite_id: str
    candidate_suite_id: str
    newly_failed_case_ids: tuple[str, ...]
    newly_passed_case_ids: tuple[str, ...]
    unchanged_case_ids: tuple[str, ...]
    comparable: bool


def run_benchmark(
    suite_id: str,
    cases: Iterable[BenchmarkCase],
    evidence: Mapping[str, EvidenceRecord],
    *,
    as_of,
    max_age_seconds: int,
) -> EvaluationReport:
    """Compare evidence coverage outputs against explicit fixtures, not factual truth."""
    if not suite_id.strip():
        raise ValueError("suite_id is required")
    items = tuple(cases)
    ids = [case.case_id for case in items]
    if any(not item.strip() for item in ids) or len(set(ids)) != len(ids):
        raise ValueError("benchmark case IDs must be non-empty and unique")
    results = []
    for case in items:
        if case.expected_status not in EXPECTED_STATUSES:
            raise ValueError("unsupported expected status")
        if len(set(case.expected_usable_evidence_ids)) != len(case.expected_usable_evidence_ids):
            raise ValueError("duplicate expected evidence reference")
        assessment = assess_hypotheses(
            (case.hypothesis,), evidence, as_of=as_of,
            max_age_seconds=max_age_seconds,
        )[0]
        mismatches = []
        if assessment.status != case.expected_status:
            mismatches.append("STATUS_MISMATCH")
        actual_ids = tuple(sorted(assessment.usable_evidence_ids))
        expected_ids = tuple(sorted(case.expected_usable_evidence_ids))
        if actual_ids != expected_ids:
            mismatches.append("EVIDENCE_COVERAGE_MISMATCH")
        results.append(CaseEvaluation(
            case.case_id, not mismatches, assessment.status, case.expected_status,
            actual_ids, expected_ids, tuple(mismatches),
        ))
    passed = sum(1 for item in results if item.passed)
    failed = len(results) - passed
    rate = passed / len(results) if results else 0.0
    return EvaluationReport(
        suite_id, tuple(results), passed, failed, rate,
        (
            "Pass rate measures agreement with authored fixtures, not truth or intelligence.",
            "Fixtures and evidence are supplied locally; no external source is authenticated.",
            "Evaluation never updates prompts, models, policies, or execution permissions.",
        ),
    )


def compare_reports(baseline: EvaluationReport, candidate: EvaluationReport) -> RegressionReport:
    """Compare case-level pass/fail states; do not silently accept new regressions."""
    baseline_map = {item.case_id: item.passed for item in baseline.case_results}
    candidate_map = {item.case_id: item.passed for item in candidate.case_results}
    comparable = set(baseline_map) == set(candidate_map)
    common = set(baseline_map) & set(candidate_map)
    newly_failed = tuple(sorted(
        case_id for case_id in common
        if baseline_map[case_id] and not candidate_map[case_id]
    ))
    newly_passed = tuple(sorted(
        case_id for case_id in common
        if not baseline_map[case_id] and candidate_map[case_id]
    ))
    unchanged = tuple(sorted(
        case_id for case_id in common
        if baseline_map[case_id] == candidate_map[case_id]
    ))
    return RegressionReport(
        baseline.suite_id, candidate.suite_id,
        newly_failed, newly_passed, unchanged, comparable,
    )
