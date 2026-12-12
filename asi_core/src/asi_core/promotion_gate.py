"""Human-gated proposal evaluation. This module never promotes models or policies."""
from dataclasses import dataclass
from math import isfinite
from threading import RLock
from typing import Iterable

from .evaluation import (
    EvaluationReport, RegressionReport, compare_reports, validate_evaluation_report,
)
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
        self._lock = RLock()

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
        if not isinstance(baseline, EvaluationReport) or not isinstance(candidate, EvaluationReport):
            raise TypeError("baseline and candidate must be EvaluationReport instances")
        if isinstance(required_evidence_ids, (str, bytes)) or isinstance(available_evidence_ids, (str, bytes)):
            raise TypeError("evidence ID collections must not be text strings")
        required = tuple(required_evidence_ids)
        available = set(available_evidence_ids)
        if any(not isinstance(item, str) or not item.strip() for item in required):
            raise ValueError("required evidence IDs must be non-empty strings")
        if any(not isinstance(item, str) or not item.strip() for item in available):
            raise ValueError("available evidence IDs must be non-empty strings")
        if len(set(required)) != len(required):
            raise ValueError("required evidence IDs must be unique")
        missing = sorted(set(required) - available)
        with self._lock:
            if proposal_id in self._ids:
                raise ValueError("duplicate proposal id")
            blockers = []
            valid_reports = {}
            for label, report in (("BASELINE", baseline), ("CANDIDATE", candidate)):
                try:
                    validate_evaluation_report(report)
                    valid_reports[label] = True
                except (TypeError, ValueError):
                    valid_reports[label] = False
                    blockers.append(f"INVALID_{label}_REPORT")
                if valid_reports[label] and not report.case_results:
                    blockers.append(f"EMPTY_{label}_SUITE")

            if all(valid_reports.values()):
                regression = compare_reports(baseline, candidate)
                if not regression.comparable:
                    blockers.append("INCOMPARABLE_CASE_SET")
                if regression.newly_failed_case_ids:
                    blockers.append("NEW_REGRESSIONS")
            else:
                regression = RegressionReport(
                    baseline.suite_id, candidate.suite_id, (), (), (), False,
                )
                blockers.append("REPORT_COMPARISON_UNAVAILABLE")

            baseline_rate = baseline.pass_rate if (
                isinstance(baseline.pass_rate, (int, float))
                and not isinstance(baseline.pass_rate, bool) and isfinite(baseline.pass_rate)
            ) else 0.0
            candidate_rate = candidate.pass_rate if (
                isinstance(candidate.pass_rate, (int, float))
                and not isinstance(candidate.pass_rate, bool) and isfinite(candidate.pass_rate)
            ) else 0.0
            if valid_reports["CANDIDATE"] and candidate.failed_count:
                blockers.append("CANDIDATE_HAS_FAILED_CASES")
            if valid_reports["CANDIDATE"] and (
                candidate.passed_count + candidate.failed_count != len(candidate.case_results)
            ):
                blockers.append("INVALID_CANDIDATE_COUNTS")
            if valid_reports["BASELINE"] and valid_reports["CANDIDATE"] and candidate_rate < baseline_rate:
                blockers.append("PASS_RATE_DECREASE")
            if missing:
                blockers.append("MISSING_REQUIRED_EVIDENCE")
            if not required:
                blockers.append("NO_REQUIRED_EVIDENCE_DECLARED")
            status = "BLOCKED" if blockers else "HUMAN_REVIEW_REQUIRED"
            result = PromotionAssessment(
                proposal_id, baseline.suite_id, candidate.suite_id, reviewer_id,
                status, tuple(dict.fromkeys(blockers)), baseline_rate, candidate_rate,
            )
            self._ledger.append("promotion_assessment_recorded", {
                "proposal_id": proposal_id,
                "baseline_suite_id": baseline.suite_id,
                "candidate_suite_id": candidate.suite_id,
                "reviewer_id": reviewer_id,
                "status": status,
                "blockers": list(result.blockers),
                "baseline_pass_rate": baseline_rate,
                "candidate_pass_rate": candidate_rate,
                "required_evidence_ids": list(required),
                "missing_evidence_ids": missing,
                "newly_failed_case_ids": list(regression.newly_failed_case_ids),
            })
            self._assessments.append(result)
            self._ids.add(proposal_id)
            return result

    def history(self) -> tuple[PromotionAssessment, ...]:
        with self._lock:
            return tuple(self._assessments)

    def verify(self) -> bool:
        with self._lock:
            events = self._ledger.events
            return (
                self._ledger.verify()
                and len(events) == len(self._assessments)
                and len(self._ids) == len(self._assessments)
            )
