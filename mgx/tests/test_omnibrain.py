import unittest

from mgx.departments import DEPARTMENTS
from mgx.omnibrain import (
    ASSET_COUNCIL_SEATS, COMMAND_DESKS, DEBATE_SEATS, REQUIRED_REVIEW_SEPARATION,
    WORKFLOW_STAGES, ReviewAssessment, ReviewDisposition, brier_score,
    evaluate_review, forecast_review_metrics, validate_command_desks,
)


class OmniBrainArchitectureTests(unittest.TestCase):
    def valid_assessment(self, **overrides):
        values = dict(
            source_ids=("source-primary-1", "source-primary-2"),
            evidence_ids=("claim-1", "claim-2"),
            dataset_hash="sha256:fixture-dataset",
            as_of_utc="2026-12-04T10:00:00Z",
            quality_status="PASS",
            independent_review_complete=True,
            strategy_validation_required=True,
            out_of_sample_pass=True,
            cost_model_complete=True,
        )
        values.update(overrides)
        return ReviewAssessment(**values)

    def test_exactly_24_unique_desks_have_valid_department_ownership(self):
        self.assertEqual(len(COMMAND_DESKS), 24)
        self.assertEqual(len({desk.desk_id for desk in COMMAND_DESKS}), 24)
        self.assertEqual(validate_command_desks(
            known_departments=(department.department_id for department in DEPARTMENTS)
        ), ())

    def test_every_desk_has_evidence_deliverables_and_hard_stops(self):
        for desk in COMMAND_DESKS:
            self.assertTrue(desk.evidence_contract, desk.desk_id)
            self.assertTrue(desk.deliverables, desk.desk_id)
            self.assertTrue(desk.hard_stops, desk.desk_id)

    def test_no_new_department_is_created(self):
        known = {department.department_id for department in DEPARTMENTS}
        for desk in COMMAND_DESKS:
            self.assertIn(desk.primary_department_id, known)
            self.assertTrue(set(desk.supporting_department_ids).issubset(known))

    def test_seven_asset_council_and_four_debate_roles_remain_distinct(self):
        self.assertEqual(len(ASSET_COUNCIL_SEATS), 7)
        self.assertEqual(len(set(ASSET_COUNCIL_SEATS)), 7)
        self.assertEqual(set(DEBATE_SEATS), {"bull", "bear", "adversarial_critic", "independent_judge"})

    def test_workflow_has_twelve_ordered_stages_and_separation_of_duties(self):
        self.assertEqual(len(WORKFLOW_STAGES), 12)
        self.assertEqual(tuple(stage[0] for stage in WORKFLOW_STAGES),
                         tuple(f"{i:02d}" for i in range(1, 13)))
        self.assertEqual(len(REQUIRED_REVIEW_SEPARATION), len(set(REQUIRED_REVIEW_SEPARATION)))

    def test_complete_review_only_reaches_human_review_not_trade_approval(self):
        disposition, flags = evaluate_review(self.valid_assessment())
        self.assertEqual(disposition, ReviewDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(flags, ("research_only_human_review_required",))

    def test_independent_veto_always_blocks_even_if_every_other_gate_passes(self):
        disposition, flags = evaluate_review(self.valid_assessment(risk_veto=True))
        self.assertEqual(disposition, ReviewDisposition.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertIn("independent_risk_veto", flags)

    def test_open_critical_audit_finding_blocks(self):
        disposition, flags = evaluate_review(self.valid_assessment(critical_findings_open=True))
        self.assertEqual(disposition, ReviewDisposition.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertIn("critical_audit_findings_open", flags)

    def test_missing_provenance_or_failed_quality_is_insufficient(self):
        disposition, flags = evaluate_review(self.valid_assessment(
            source_ids=(), quality_status="QUARANTINED",
        ))
        self.assertEqual(disposition, ReviewDisposition.INSUFFICIENT_EVIDENCE)
        self.assertIn("source_ids_missing", flags)
        self.assertIn("data_quality_not_passed", flags)

    def test_strategy_without_cost_or_out_of_sample_evidence_is_insufficient(self):
        disposition, flags = evaluate_review(self.valid_assessment(
            out_of_sample_pass=False, cost_model_complete=False,
        ))
        self.assertEqual(disposition, ReviewDisposition.INSUFFICIENT_EVIDENCE)
        self.assertIn("out_of_sample_validation_missing", flags)
        self.assertIn("complete_cost_model_missing", flags)

    def test_non_utc_or_invalid_timestamp_is_insufficient(self):
        disposition, flags = evaluate_review(self.valid_assessment(as_of_utc="2026-12-04T10:00:00+02:00"))
        self.assertEqual(disposition, ReviewDisposition.INSUFFICIENT_EVIDENCE)
        self.assertIn("as_of_utc_invalid_or_missing", flags)

    def test_unresolved_material_disagreement_is_no_trade(self):
        disposition, flags = evaluate_review(self.valid_assessment(unresolved_conflict=True))
        self.assertEqual(disposition, ReviewDisposition.CONFLICTED_NO_TRADE)
        self.assertIn("material_disagreement_unresolved", flags)

    def test_brier_score_and_invalid_inputs(self):
        self.assertAlmostEqual(brier_score((0.9, 0.2), (1, 0)), 0.025)
        with self.assertRaises(ValueError):
            brier_score((), ())
        with self.assertRaises(ValueError):
            brier_score((1.2,), (1,))
        with self.assertRaises(ValueError):
            brier_score((0.5,), (2,))

    def test_forecast_metrics_reject_invalid_counts_and_boolean_scores(self):
        self.assertEqual(
            forecast_review_metrics(forecast_count=-1, resolved_count=0, brier=0.2, benchmark_brier=0.3),
            ("invalid_forecast_counts",),
        )
        self.assertIn(
            "invalid_calibration_metric",
            forecast_review_metrics(forecast_count=30, resolved_count=30, brier=True, benchmark_brier=0.3),
        )

    def test_forecast_metrics_require_sample_and_benchmark(self):
        flags = forecast_review_metrics(
            forecast_count=12, resolved_count=10, brier=0.3, benchmark_brier=0.2,
        )
        self.assertIn("calibration_sample_below_30", flags)
        self.assertIn("unresolved_forecasts_present", flags)
        self.assertIn("worse_than_baseline_calibration", flags)


if __name__ == "__main__":
    unittest.main()
