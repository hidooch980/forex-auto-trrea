import unittest

from mgx.account_survival import GuardResult
from mgx.strategy_selector import (
    StrategyCandidate, StrategySelectorError, select_strategy_for_review,
)
from mgx.strategy_validation import StrategyValidationReport, ValidationDisposition


NOW = "2026-12-07T00:00:00Z"


def report(strategy_id="mean_reversion", version="a" * 64, *, instrument="EURUSD",
           as_of=NOW, expectancy=1.2, profit_factor=1.5, drawdown=4.0,
           disposition=ValidationDisposition.PASS_FOR_HUMAN_REVIEW,
           human=True, execution=False, holdout=True):
    return StrategyValidationReport(
        strategy_id=strategy_id,
        strategy_version_hash=version,
        instrument_id=instrument,
        as_of_utc=as_of,
        disposition=disposition,
        reasons=(),
        fold_count=3,
        out_of_sample_metrics=({"expectancy": 1.0},),
        frozen_holdout_metrics=(
            {"expectancy": expectancy, "profit_factor": profit_factor,
             "max_drawdown_pct": drawdown, "trade_count": 100}
            if holdout else None
        ),
        dataset_ids=("dataset-1",),
        source_ids=("source-1",),
        evidence_ids=("evidence-1",),
        dataset_manifest_hash="b" * 64,
        report_hash="c" * 64,
        human_approval_required=human,
        execution_allowed=execution,
    )


def guard(status="PASS", blockers=()):
    return GuardResult(
        daily_loss_remaining=100.0,
        maximum_drawdown_remaining=500.0,
        daily_drawdown_used=0.0,
        maximum_drawdown_used=0.0,
        available_margin=10000.0,
        margin_level_pct=500.0,
        open_risk=0.0,
        correlation_exposure=(),
        compliance_status=status,
        blockers=tuple(blockers),
    )


def candidate(strategy_id, version, *, regimes=("TREND",), validation=None,
              account_guard=None, risk=0.5):
    return StrategyCandidate(
        strategy_id=strategy_id,
        version_hash=version,
        instrument_id="EURUSD",
        supported_regimes=regimes,
        validation_report=validation or report(strategy_id, version),
        account_guard=account_guard or guard(),
        required_risk_pct=risk,
    )


class StrategySelectorTests(unittest.TestCase):
    def test_selects_best_validated_candidate_for_human_review(self):
        slow = candidate("slow", "a" * 64, validation=report("slow", "a" * 64, expectancy=0.8))
        fast = candidate("fast", "b" * 64, validation=report("fast", "b" * 64, expectancy=1.4))
        result = select_strategy_for_review(
            (slow, fast), instrument_id="EURUSD", regime_id="TREND",
            as_of_utc=NOW, available_risk_pct=1.0,
        )
        self.assertEqual(result.status, "SELECTED_FOR_HUMAN_REVIEW")
        self.assertEqual(result.selected_candidate_id, "fast:" + "b" * 64)
        self.assertEqual(result.ranked_candidate_ids[0], result.selected_candidate_id)
        self.assertTrue(result.human_approval_required)
        self.assertFalse(result.execution_allowed)
        self.assertFalse(result.is_trade_signal)

    def test_candidate_gates_fail_closed(self):
        cases = [
            ({"regimes": ("RANGE",)}, "regime_not_supported"),
            ({"account_guard": guard("BLOCKED", ("daily_loss_limit_reached",))}, "account_guard_has_blockers"),
            ({"account_guard": guard("UNKNOWN")}, "account_or_prop_compliance_not_passed"),
            ({"risk": 2.0}, "candidate_risk_exceeds_available_budget"),
            ({"validation": report(disposition=ValidationDisposition.REJECT)}, "strategy_not_validated_for_human_review"),
            ({"validation": report(holdout=False)}, "frozen_holdout_metrics_missing"),
            ({"validation": report(as_of="2026-12-08T00:00:00Z")}, "validation_report_from_future"),
            ({"validation": report(human=False)}, "validation_execution_boundary_invalid"),
            ({"validation": report(execution=True)}, "validation_execution_boundary_invalid"),
        ]
        for changes, expected in cases:
            with self.subTest(expected=expected):
                item = candidate("mean_reversion", "a" * 64, **changes)
                result = select_strategy_for_review(
                    (item,), instrument_id="EURUSD", regime_id="TREND",
                    as_of_utc=NOW, available_risk_pct=1.0,
                )
                self.assertEqual(result.status, "NO_VALIDATED_CANDIDATE")
                self.assertIsNone(result.selected_candidate_id)
                reasons = dict(result.rejected_candidates)[item.strategy_id + ":" + item.version_hash]
                self.assertIn(expected, reasons)

    def test_instrument_and_version_mismatch_are_rejected(self):
        item = candidate(
            "mean_reversion", "a" * 64,
            validation=report("other", "a" * 64, instrument="GBPUSD"),
        )
        result = select_strategy_for_review(
            (item,), instrument_id="EURUSD", regime_id="TREND",
            as_of_utc=NOW, available_risk_pct=1.0,
        )
        reasons = dict(result.rejected_candidates)[item.strategy_id + ":" + item.version_hash]
        self.assertIn("validation_strategy_mismatch", reasons)
        self.assertIn("validation_instrument_mismatch", reasons)

    def test_duplicate_candidates_and_untyped_rows_rejected(self):
        item = candidate("mean_reversion", "a" * 64)
        with self.assertRaisesRegex(StrategySelectorError, "duplicate_strategy_candidate"):
            select_strategy_for_review(
                (item, item), instrument_id="EURUSD", regime_id="TREND",
                as_of_utc=NOW, available_risk_pct=1.0,
            )
        with self.assertRaisesRegex(StrategySelectorError, "candidates_must_be_typed"):
            select_strategy_for_review(
                (object(),), instrument_id="EURUSD", regime_id="TREND",
                as_of_utc=NOW, available_risk_pct=1.0,
            )

    def test_risk_percentages_are_bounded(self):
        item = candidate("mean_reversion", "a" * 64, risk=101.0)
        result = select_strategy_for_review(
            (item,), instrument_id="EURUSD", regime_id="TREND",
            as_of_utc=NOW, available_risk_pct=100.0,
        )
        reasons = dict(result.rejected_candidates)[item.strategy_id + ":" + item.version_hash]
        self.assertIn("required_risk_pct_over_100", reasons)
        with self.assertRaisesRegex(StrategySelectorError, "available_risk_pct_over_100"):
            select_strategy_for_review(
                (item,), instrument_id="EURUSD", regime_id="TREND",
                as_of_utc=NOW, available_risk_pct=101.0,
            )

    def test_zero_risk_budget_returns_no_candidate(self):
        item = candidate("mean_reversion", "a" * 64)
        result = select_strategy_for_review(
            (item,), instrument_id="EURUSD", regime_id="TREND",
            as_of_utc=NOW, available_risk_pct=0.0,
        )
        self.assertEqual(result.status, "NO_VALIDATED_CANDIDATE")


if __name__ == "__main__":
    unittest.main()
