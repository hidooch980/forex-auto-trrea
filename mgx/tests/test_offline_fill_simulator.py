import unittest

from mgx.offline_fill_simulator import (
    BacktestTradePlan,
    FillSimulationError,
    QuoteBar,
    simulate_trade,
)
from mgx.strategy_validation import _validate_trade


def bar(
    bar_id, start, end, *,
    bid_open=1.099, bid_high=1.105, bid_low=1.095, bid_close=1.101,
    ask_open=1.101, ask_high=1.107, ask_low=1.097, ask_close=1.103,
    dataset_id="dataset-1", dataset_hash="a" * 64,
):
    return QuoteBar(
        bar_id=bar_id, instrument_id="EURUSD",
        dataset_id=dataset_id, dataset_hash=dataset_hash,
        start_time_utc=start, end_time_utc=end,
        bid_open=bid_open, bid_high=bid_high, bid_low=bid_low, bid_close=bid_close,
        ask_open=ask_open, ask_high=ask_high, ask_low=ask_low, ask_close=ask_close,
        source_ids=("source-mt5",), evidence_ids=(f"evidence-{bar_id}",),
    )


def plan(**overrides):
    args = {
        "trade_id": "trade-1", "strategy_id": "strat-v1",
        "instrument_id": "EURUSD", "side": "BUY",
        "signal_time_utc": "2026-12-05T09:59:00Z",
        "pnl_currency": "USD", "position_units": 1000,
        "contract_multiplier": 1.0, "stop_loss": 1.09,
        "take_profit": 1.11, "max_holding_bars": 3,
        "max_entry_delay_seconds": 300,
        "commission_per_unit_per_side": 0.00001,
        "slippage_price_per_side": 0.0001,
        "market_impact_price_per_side": 0.00005,
    }
    args.update(overrides)
    return BacktestTradePlan(**args)


class OfflineFillSimulatorTests(unittest.TestCase):
    def test_buy_target_generates_strategy_validation_record(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z",
                bid_high=1.112, ask_high=1.114),
        )
        result = simulate_trade(plan(), rows)
        self.assertEqual(result.exit_reason, "TAKE_PROFIT")
        self.assertAlmostEqual(result.trade.gross_pnl, 11.0)
        self.assertAlmostEqual(result.trade.spread_cost, 2.0)
        self.assertGreater(result.trade.total_cost, 2.0)
        self.assertAlmostEqual(result.trade.net_pnl,
                               result.trade.gross_pnl - result.trade.total_cost)
        self.assertFalse(result.execution_allowed)
        self.assertTrue(result.human_approval_required)
        _validate_trade(result.trade, strategy_id="strat-v1",
                        instrument_id="EURUSD", base_currency="USD")

    def test_ambiguous_bar_resolves_stop_first(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z",
                bid_high=1.12, bid_low=1.08, ask_high=1.122, ask_low=1.082),
        )
        result = simulate_trade(plan(), rows)
        self.assertEqual(result.exit_reason, "STOP_AMBIGUOUS_BAR")
        self.assertTrue(result.stop_target_ambiguous)

    def test_stop_gap_fills_at_worse_open(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z"),
            bar("b2", "2026-12-05T10:05:00Z", "2026-12-05T10:10:00Z",
                bid_open=1.085, bid_high=1.09, bid_low=1.08, bid_close=1.087,
                ask_open=1.087, ask_high=1.092, ask_low=1.082, ask_close=1.089),
        )
        result = simulate_trade(plan(), rows)
        self.assertEqual(result.exit_reason, "STOP_GAP")
        self.assertLess(result.exit_fill_price, 1.085)

    def test_short_target_uses_ask_side(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z",
                bid_open=1.099, bid_high=1.103, bid_low=1.085, bid_close=1.09,
                ask_open=1.101, ask_high=1.105, ask_low=1.087, ask_close=1.092),
        )
        result = simulate_trade(
            plan(side="SELL", stop_loss=1.11, take_profit=1.09), rows
        )
        self.assertEqual(result.exit_reason, "TAKE_PROFIT")
        self.assertEqual(result.trade.side, "SELL")

    def test_no_bar_after_signal_is_rejected(self):
        rows = (bar("b1", "2026-12-05T09:50:00Z", "2026-12-05T09:55:00Z"),)
        with self.assertRaises(FillSimulationError):
            simulate_trade(plan(), rows)

    def test_entry_delay_limit_is_enforced(self):
        rows = (bar("b1", "2026-12-05T11:00:00Z", "2026-12-05T11:05:00Z"),)
        with self.assertRaises(FillSimulationError):
            simulate_trade(plan(max_entry_delay_seconds=60), rows)

    def test_crossed_quote_is_rejected(self):
        rows = (bar(
            "b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z",
            ask_open=1.098,
        ),)
        with self.assertRaises(FillSimulationError):
            simulate_trade(plan(), rows)

    def test_mixed_dataset_revisions_are_rejected(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z"),
            bar("b2", "2026-12-05T10:05:00Z", "2026-12-05T10:10:00Z",
                dataset_id="dataset-2", dataset_hash="b" * 64),
        )
        with self.assertRaises(FillSimulationError):
            simulate_trade(plan(max_holding_bars=2), rows)

    def test_time_exit_applies_swap_and_funding(self):
        rows = (
            bar("b1", "2026-12-05T10:00:00Z", "2026-12-06T10:00:00Z",
                bid_high=1.105, bid_low=1.095, bid_close=1.101,
                ask_high=1.107, ask_low=1.097, ask_close=1.103),
        )
        result = simulate_trade(plan(
            stop_loss=1.08, take_profit=1.12,
            swap_cost_per_unit_per_day=0.001,
            funding_cost_per_unit_per_day=0.002,
        ), rows)
        self.assertEqual(result.exit_reason, "MAX_HOLDING_BARS")
        self.assertAlmostEqual(result.trade.swap_cost, 1.0)
        self.assertAlmostEqual(result.trade.funding_cost, 2.0)


if __name__ == "__main__":
    unittest.main()
