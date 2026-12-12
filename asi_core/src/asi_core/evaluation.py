"""Deterministic, evidence-bounded evaluation; metrics are not truth scores."""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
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


def validate_evaluation_report(report: EvaluationReport) -> None:
    """Validate report structure and derived metrics before downstream decisions."""
    if not isinstance(report, EvaluationReport):
        raise TypeError("report must be an EvaluationReport")
    if not isinstance(report.suite_id, str) or not report.suite_id.strip():
        raise ValueError("suite_id is required")
    if not isinstance(report.case_results, tuple):
        raise TypeError("case_results must be an immutable tuple")
    seen = set()
    for item in report.case_results:
        if not isinstance(item, CaseEvaluation):
            raise TypeError("case_results must contain CaseEvaluation records")
        if not isinstance(item.case_id, str) or not item.case_id.strip():
            raise ValueError("case IDs must be non-empty strings")
        if item.case_id in seen:
            raise ValueError("case IDs must be unique")
        seen.add(item.case_id)
        if not isinstance(item.passed, bool):
            raise ValueError("case passed state must be boolean")
        if (not isinstance(item.actual_status, str) or item.actual_status not in EXPECTED_STATUSES
                or not isinstance(item.expected_status, str)
                or item.expected_status not in EXPECTED_STATUSES):
            raise ValueError("case status is unsupported")
        for values in (item.actual_usable_evidence_ids, item.expected_usable_evidence_ids, item.mismatches):
            if not isinstance(values, tuple):
                raise TypeError("case evidence IDs and mismatches must be immutable tuples")
            if any(not isinstance(value, str) or not value.strip() for value in values):
                raise ValueError("case evidence IDs and mismatches must be non-empty strings")
            if len(set(values)) != len(values):
                raise ValueError("case evidence IDs and mismatches must be unique")
        if item.passed != (not item.mismatches):
            raise ValueError("case passed state conflicts with mismatch details")
    actual_passed = sum(1 for item in report.case_results if item.passed)
    actual_failed = len(report.case_results) - actual_passed
    if report.passed_count != actual_passed or report.failed_count != actual_failed:
        raise ValueError("report counts do not match case results")
    if (not isinstance(report.pass_rate, (int, float)) or isinstance(report.pass_rate, bool)
            or not isfinite(report.pass_rate)):
        raise ValueError("pass_rate must be a finite number")
    expected_rate = actual_passed / len(report.case_results) if report.case_results else 0.0
    if not 0.0 <= report.pass_rate <= 1.0 or abs(report.pass_rate - expected_rate) > 1e-12:
        raise ValueError("pass_rate does not match case results")
    if not isinstance(report.limitations, tuple) or any(
        not isinstance(value, str) or not value.strip() for value in report.limitations
    ):
        raise ValueError("report limitations must be a tuple of non-empty strings")


def run_benchmark(
    suite_id: str,
    cases: Iterable[BenchmarkCase],
    evidence: Mapping[str, EvidenceRecord],
    *,
    as_of: datetime,
    max_age_seconds: int,
) -> EvaluationReport:
    """Compare evidence coverage outputs against explicit fixtures, not factual truth."""
    if not isinstance(suite_id, str) or not suite_id.strip():
        raise ValueError("suite_id is required")
    items = tuple(cases)
    if any(not isinstance(case, BenchmarkCase) for case in items):
        raise TypeError("all cases must be BenchmarkCase instances")
    ids = [case.case_id for case in items]
    if any(not isinstance(item, str) or not item.strip() for item in ids) or len(set(ids)) != len(ids):
        raise ValueError("benchmark case IDs must be non-empty and unique")
    results = []
    for case in items:
        if not isinstance(case.hypothesis, Hypothesis):
            raise TypeError("benchmark case hypothesis must be a Hypothesis")
        if not isinstance(case.expected_status, str) or case.expected_status not in EXPECTED_STATUSES:
            raise ValueError("unsupported expected status")
        if not isinstance(case.expected_usable_evidence_ids, tuple):
            raise TypeError("expected evidence IDs must be an immutable tuple")
        if any(not isinstance(value, str) or not value.strip()
               for value in case.expected_usable_evidence_ids):
            raise ValueError("expected evidence IDs must be non-empty strings")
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
    validate_evaluation_report(baseline)
    validate_evaluation_report(candidate)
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
