from __future__ import annotations

from dataclasses import replace
import unittest

from mgx.strategy_validation import evaluate_feature_ablation
from mgx.tests.test_strategy_validation import fold, policy, trade, validate


class FeatureAblationTests(unittest.TestCase):
    def test_feature_that_passes_without_worsening_oos_is_kept(self):
        baseline = validate()
        feature = validate(strategy_version_hash="d" * 64)
        verdict = evaluate_feature_ablation(baseline, feature, feature_id="regime_gate", policy=policy())
        self.assertEqual((verdict.verdict, verdict.reasons), ("KEEP", ()))
        self.assertIs(verdict.execution_allowed, False)
        self.assertIs(verdict.human_approval_required, True)

    def test_worse_oos_expectancy_is_pruned(self):
        baseline = validate(folds=(fold(pnl=30.0),))
        feature = validate(folds=(fold(pnl=20.0),), strategy_version_hash="d" * 64)
        verdict = evaluate_feature_ablation(baseline, feature, feature_id="news_filter", policy=policy())
        self.assertEqual(verdict.verdict, "PRUNE")
        self.assertIn("oos_expectancy_worsened", verdict.reasons)
        tolerant = evaluate_feature_ablation(baseline, feature, feature_id="news_filter",
                                             policy=policy(), max_expectancy_worsening=100.0)
        self.assertNotIn("oos_expectancy_worsened", tolerant.reasons)

    def test_worse_oos_drawdown_is_pruned(self):
        baseline = validate()
        losing = fold(pnl=20.0)
        losing = replace(losing, out_of_sample=(trade("oos-1", 4, pnl=-50.0), trade("oos-2", 5, pnl=200.0)))
        feature = validate(folds=(losing,), strategy_version_hash="d" * 64)
        verdict = evaluate_feature_ablation(baseline, feature, feature_id="exit", policy=policy())
        self.assertEqual(verdict.verdict, "PRUNE")
        self.assertIn("oos_drawdown_worsened", verdict.reasons)

    def test_failing_or_incomparable_or_tampered_reports_are_pruned(self):
        baseline = validate()
        failing = validate(folds=(fold(pnl=-10.0),))
        self.assertIn("feature_on_not_passing:REJECT",
                      evaluate_feature_ablation(baseline, failing, feature_id="x", policy=policy()).reasons)
        self.assertIn("validation_policy_mismatch",
                      evaluate_feature_ablation(baseline, validate(), feature_id="x", policy=policy(),
                                                feature_policy=policy(maximum_drawdown_pct=20)).reasons)
        tampered = replace(validate(), report_hash="0" * 64)
        verdict = evaluate_feature_ablation(baseline, tampered, feature_id="x", policy=policy())
        self.assertEqual(verdict.verdict, "PRUNE")
        self.assertIn("feature_on_report_integrity_failed", verdict.reasons)


if __name__ == "__main__":
    unittest.main()
