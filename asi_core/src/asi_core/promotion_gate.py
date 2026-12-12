"""Human-gated proposal evaluation. This module never promotes models or policies."""
from dataclasses import dataclass
from math import isfinite
from typing import Iterable

from .evaluation import EvaluationReport, compare_reports
from .ledger import EvidenceLedger


@dataclass(frozen=True)
class PromotionAssessment:
    proposal_id: str
    baseline_suite_id: str
    candidate_suite_id: str
    reviewer_id: str
    status: str
    blockers: tuple[str, ...]
    baseline_pass_rate: float
    candidate_pass_rate: float
    execution_authorized: bool = False
    promotion_performed: bool = False


class PromotionGate:
    """Records evaluation outcomes; even a clean candidate only becomes reviewable."""

    def __init__(self) -> None:
        self._assessments: list[PromotionAssessment] = []
        self._ids: set[str] = set()
        self._ledger = EvidenceLedger()

    def assess(
        self,
        proposal_id: str,
        baseline: EvaluationReport,
        candidate: EvaluationReport,
        *,
        reviewer_id: str,
        required_evidence_ids: Iterable[str],
        available_evidence_ids: Iterable[str],
    ) -> PromotionAssessment:
        for name, value in (("proposal_id", proposal_id), ("reviewer_id", reviewer_id)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if proposal_id in self._ids:
            raise ValueError("duplicate proposal id")
        required = tuple(required_evidence_ids)
        if any(not isinstance(item, str) or not item.strip() for item in required):
            raise ValueError("required evidence IDs must be non-empty strings")
        if len(set(required)) != len(required):
            raise ValueError("required evidence IDs must be unique")
        missing = sorted(set(required) - set(available_evidence_ids))
        regression = compare_reports(baseline, candidate)
        blockers = []
        if not regression.comparable:
            blockers.append("INCOMPARABLE_CASE_SET")
        for label, report in (("BASELINE", baseline), ("CANDIDATE", candidate)):
            actual_passed = sum(1 for item in report.case_results if item.passed)
            actual_failed = len(report.case_results) - actual_passed
            expected_rate = actual_passed / len(report.case_results) if report.case_results else 0.0
            if (
                report.passed_count != actual_passed
                or report.failed_count != actual_failed
                or not isfinite(report.pass_rate)
                or not 0.0 <= report.pass_rate <= 1.0
                or abs(report.pass_rate - expected_rate) > 1e-12
            ):
                blockers.append(f"INVALID_{label}_REPORT")
            if not report.case_results:
                blockers.append(f"EMPTY_{label}_SUITE")
        if regression.newly_failed_case_ids:
            blockers.append("NEW_REGRESSIONS")
        if candidate.failed_count:
            blockers.append("CANDIDATE_HAS_FAILED_CASES")
        if candidate.passed_count + candidate.failed_count != len(candidate.case_results):
            blockers.append("INVALID_CANDIDATE_COUNTS")
        if candidate.pass_rate < baseline.pass_rate:
            blockers.append("PASS_RATE_DECREASE")
        if missing:
            blockers.append("MISSING_REQUIRED_EVIDENCE")
        if not required:
            blockers.append("NO_REQUIRED_EVIDENCE_DECLARED")
        status = "BLOCKED" if blockers else "HUMAN_REVIEW_REQUIRED"
        result = PromotionAssessment(
            proposal_id, baseline.suite_id, candidate.suite_id, reviewer_id,
            status, tuple(blockers), baseline.pass_rate, candidate.pass_rate,
        )
        self._ledger.append("promotion_assessment_recorded", {
            "proposal_id": proposal_id,
            "baseline_suite_id": baseline.suite_id,
            "candidate_suite_id": candidate.suite_id,
            "reviewer_id": reviewer_id,
            "status": status,
            "blockers": list(blockers),
            "baseline_pass_rate": baseline.pass_rate,
            "candidate_pass_rate": candidate.pass_rate,
            "required_evidence_ids": list(required),
            "missing_evidence_ids": missing,
            "newly_failed_case_ids": list(regression.newly_failed_case_ids),
        })
        self._assessments.append(result)
        self._ids.add(proposal_id)
        return result

    def history(self) -> tuple[PromotionAssessment, ...]:
        return tuple(self._assessments)

    def verify(self) -> bool:
        events = self._ledger.events
        return (
            self._ledger.verify()
            and len(events) == len(self._assessments)
            and len(self._ids) == len(self._assessments)
        )
