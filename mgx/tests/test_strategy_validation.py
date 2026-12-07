from __future__ import annotations

import unittest
from dataclasses import replace

from mgx.strategy_validation import (
    StrategyTradeResult, ValidationDisposition, ValidationPolicy,
    WalkForwardFold, StrategyValidationError, assert_no_execution_authority,
    validate_strategy, verify_strategy_validation_report,
)


AS_OF = "2026-12-05T00:00:00Z"


def trade(trade_id, day, *, pnl=20.0, costs=2.0, feature_time=None):
    entry = f"2026-01-{day:02d}T10:00:00Z"
    exit_time = f"2026-01-{day:02d}T11:00:00Z"
    return StrategyTradeResult(
        trade_id, "strategy-v1", "EURUSD", "BUY", entry, exit_time,
        feature_time or f"2026-01-{day:02d}T09:59:00Z", "USD",
        pnl, costs * 0.25, costs * 0.25, costs * 0.1, costs * 0.1,
        costs * 0.2, costs * 0.1, "dataset-v1", "a" * 64,
        ("historical-feed",), (f"evidence-{trade_id}",),
    )


def fold(*, pnl=20.0):
    return WalkForwardFold(
        "fold-1",
        (trade("train-1", 1), trade("train-2", 2)),
        (trade("validation-1", 3),),
        (trade("oos-1", 4, pnl=pnl), trade("oos-2", 5, pnl=pnl)),
    )


def policy(**changes):
    values = dict(
        minimum_folds=1, minimum_training_trades=2,
        minimum_validation_trades=1, minimum_oos_trades_per_fold=2,
        minimum_holdout_trades=2, base_currency="USD",
        initial_equity=10000, maximum_drawdown_pct=10,
        minimum_profit_factor=1, minimum_expectancy=0,
        trials_tested=1, require_frozen_holdout=True,
    )
    values.update(changes)
    return ValidationPolicy(**values)


def validate(**changes):
    values = dict(
        strategy_id="strategy-v1", strategy_version_hash="c" * 64,
        instrument_id="EURUSD", as_of_utc=AS_OF,
        folds=(fold(),),
        frozen_holdout=(trade("holdout-1", 6), trade("holdout-2", 7)),
        holdout_frozen=True, policy=policy(),
    )
    values.update(changes)
    return validate_strategy(**values)


class StrategyValidationTests(unittest.TestCase):
    def test_walk_forward_and_frozen_holdout_pass_for_human_review_only(self):
        report = validate()
        self.assertEqual(report.disposition, ValidationDisposition.PASS_FOR_HUMAN_REVIEW)
        self.assertTrue(report.human_approval_required)
        self.assertFalse(report.execution_allowed)
        self.assertEqual(report.fold_count, 1)
        self.assertEqual(report.out_of_sample_metrics[0]["trade_count"], 2)
        self.assertEqual(report.frozen_holdout_metrics["trade_count"], 2)
        self.assertEqual(report.out_of_sample_metrics[0]["total_cost"], 4.0)
        assert_no_execution_authority(report)

    def test_costs_are_deducted_before_performance_metrics(self):
        report = validate()
        self.assertEqual(report.out_of_sample_metrics[0]["net_profit"], 36.0)
        self.assertEqual(report.out_of_sample_metrics[0]["expectancy"], 18.0)

    def test_feature_timestamp_after_entry_is_rejected_as_lookahead(self):
        bad_fold = WalkForwardFold(
            "fold-1",
            (trade("train-1", 1), trade("train-2", 2)),
            (trade("validation-1", 3),),
            (trade("oos-1", 4, feature_time="2026-01-04T10:01:00Z"),
             trade("oos-2", 5)),
        )
        with self.assertRaisesRegex(StrategyValidationError, "lookahead_feature_timestamp_after_entry"):
            validate(folds=(bad_fold,))

    def test_walk_forward_segments_must_be_strictly_chronological(self):
        bad_fold = WalkForwardFold(
            "fold-1", (trade("train-1", 1), trade("train-2", 2)),
            (trade("validation-1", 2),),
            (trade("oos-1", 4), trade("oos-2", 5)),
        )
        with self.assertRaisesRegex(StrategyValidationError, "not_strictly_chronological"):
            validate(folds=(bad_fold,))

    def test_unfrozen_holdout_and_multiple_testing_cannot_pass(self):
        report = validate(holdout_frozen=False)
        self.assertEqual(report.disposition, ValidationDisposition.INSUFFICIENT_DATA)
        self.assertIn("frozen_holdout_not_confirmed", report.reasons)
        multiple = validate(policy=policy(trials_tested=3))
        self.assertEqual(multiple.disposition, ValidationDisposition.INSUFFICIENT_DATA)
        self.assertIn("multiple_testing_correction_not_implemented", multiple.reasons)

    def test_insufficient_oos_or_holdout_samples_cannot_pass(self):
        report = validate(policy=policy(minimum_oos_trades_per_fold=3))
        self.assertEqual(report.disposition, ValidationDisposition.INSUFFICIENT_DATA)
        self.assertIn("fold-1:out_of_sample_sample_below_policy", report.reasons)

    def test_negative_net_performance_is_rejected(self):
        report = validate(folds=(fold(pnl=-10),),
                          frozen_holdout=(trade("holdout-1", 6, pnl=-10),
                                          trade("holdout-2", 7, pnl=-10)))
        self.assertEqual(report.disposition, ValidationDisposition.REJECT)
        self.assertIn("fold_1:oos_expectancy_below_policy", report.reasons)

    def test_report_hash_is_deterministic(self):
        first, second = validate(), validate()
        self.assertEqual(first.report_hash, second.report_hash)
        self.assertEqual(first.dataset_manifest_hash, second.dataset_manifest_hash)

    def test_aggregate_cost_overflow_is_rejected(self):
        bad = replace(trade("oos-1", 4), spread_cost=1e308,
                      commission_cost=1e308, swap_cost=1e308)
        bad_fold = WalkForwardFold(
            "fold-1", (trade("train-1", 1), trade("train-2", 2)),
            (trade("validation-1", 3),), (bad, trade("oos-2", 5)),
        )
        with self.assertRaisesRegex(StrategyValidationError, "overflow"):
            validate(folds=(bad_fold,))

    def test_report_integrity_detects_modified_or_malformed_payload(self):
        report = validate()
        self.assertTrue(verify_strategy_validation_report(report))
        self.assertFalse(verify_strategy_validation_report(
            replace(report, reasons=("modified",))
        ))
        self.assertFalse(verify_strategy_validation_report(
            replace(report, report_hash="not-a-hash")
        ))

    def test_future_exit_after_validation_asof_is_rejected(self):
        with self.assertRaisesRegex(StrategyValidationError, "validation_as_of_precedes_dataset_data"):
            validate(as_of_utc="2026-01-06T10:30:00Z")


if __name__ == "__main__":
    unittest.main()
