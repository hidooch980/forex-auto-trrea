import unittest
from mgx.market_structure import Candle, MarketStructureError, confirmed_pivots, detect_order_blocks, detect_trendlines, validate_candles

def make_rows(highs, lows, opens=None, closes=None):
    opens = opens or [(h+l)/2 for h,l in zip(highs,lows)]
    closes = closes or opens
    return [Candle(f"2026-01-01T00:{i:02d}:00Z",o,h,l,c,100)
            for i,(h,l,o,c) in enumerate(zip(highs,lows,opens,closes))]

class MarketStructureTests(unittest.TestCase):
    def test_pivot_confirmation_waits_for_right_window(self):
        rows = make_rows([10,11,15,12,11,10],[8,9,10,9,8,7])
        peak = next(p for p in confirmed_pivots(rows,left=1,right=2) if p.kind=="high")
        self.assertEqual((peak.index,peak.confirmed_index),(2,4))

    def test_legacy_trendline_api_delegates_to_canonical_geometry(self):
        from mgx.chart_geometry import (
            GeometryCandle,
            build_latest_pivot_trendlines,
        )

        rows = make_rows(
            [11,12,11,13,12,14,13,15],
            [8,7,8,8,9,9,10,10],
        )
        geometry_rows = tuple(
            GeometryCandle(
                timestamp_utc=row.timestamp_utc,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
                volume_kind="UNKNOWN",
            )
            for row in rows
        )
        self.assertEqual(
            detect_trendlines(rows, left=1, right=1, tolerance_fraction=0.03),
            build_latest_pivot_trendlines(
                geometry_rows, left=1, right=1, tolerance_fraction=0.03
            ),
        )

    def test_legacy_trendline_adapter_preserves_domain_error(self):
        rows = make_rows([10,11,12,13,14], [8,9,10,11,12])
        with self.assertRaises(MarketStructureError):
            detect_trendlines(rows, tolerance_fraction=float("nan"))
        with self.assertRaises(MarketStructureError):
            detect_trendlines(rows, left=True, right=1)

    def test_trendline_candidates_never_become_trade_signals(self):
        rows = make_rows([11,12,11,13,12,14,13,15],[8,7,8,8,9,9,10,10])
        lines = detect_trendlines(rows,left=1,right=1,tolerance_fraction=0.03)
        self.assertTrue(all(x["is_trade_signal"] is False for x in lines))
        self.assertTrue(all("validated_by_third_touch" in x for x in lines))

    def test_invalid_ohlc_rejected(self):
        rows = make_rows([10,11,12,13,14],[8,9,10,11,12])
        rows[2] = Candle(rows[2].timestamp_utc,10,9,8,10,1)
        with self.assertRaises(MarketStructureError): validate_candles(rows)

    def test_boolean_ohlcv_values_rejected(self):
        rows = make_rows([10,11,12,13,14],[8,9,10,11,12])
        rows[2] = Candle(rows[2].timestamp_utc, True, 12, 10, 11, 100)
        with self.assertRaises(MarketStructureError): validate_candles(rows)

    def test_naive_timestamp_rejected(self):
        rows = make_rows([10,11,12,13,14],[8,9,10,11,12])
        rows[0] = Candle("2026-01-01T00:00:00",9,10,8,9,1)
        with self.assertRaises(MarketStructureError): validate_candles(rows)

    def test_order_block_output_is_research_only(self):
        rows = make_rows([10,11,15,12,11,10,16,15,14],[8,9,10,9,8,7,11,10,9],
                         [9,10,11,11,10,9,12,14,13],[9.5,10.5,14,10,9,8,15,13,12])
        result = detect_order_blocks(rows,pivot_left=1,pivot_right=1,lookback=5)
        self.assertTrue(all(x["is_trade_signal"] is False for x in result))
        self.assertTrue(all(x["status"] in {"invalidated","mitigated","unmitigated"} for x in result))


    def test_order_block_lifecycle_is_bounded_by_as_of_cutoff(self):
        rows = make_rows(
            [10,12,15,13,12,17,16,13],
            [8,9,10,9,8,9,10,7],
            [9,11,12,12,11,10,14,8],
            [9.5,11.5,14,11,9,16,15,7.5],
        )
        historical = detect_order_blocks(
            rows, pivot_left=1, pivot_right=1, lookback=3, as_of_index=5
        )
        candidate = next(
            item for item in historical
            if item["kind"] == "bullish" and item["displacement_index"] == 5
        )
        self.assertEqual(candidate["status"], "unmitigated")
        self.assertEqual(candidate["as_of_index"], 5)
        self.assertEqual(candidate["as_of_timestamp_utc"], rows[5].timestamp_utc)

        latest = detect_order_blocks(rows, pivot_left=1, pivot_right=1, lookback=3)
        latest_candidate = next(
            item for item in latest
            if item["kind"] == "bullish" and item["displacement_index"] == 5
        )
        self.assertEqual(latest_candidate["status"], "invalidated")
        self.assertEqual(latest_candidate["as_of_index"], len(rows)-1)

    def test_order_block_rejects_invalid_as_of_index(self):
        rows = make_rows([10,11,15,12,11,10],[8,9,10,9,8,7])
        with self.assertRaises(MarketStructureError):
            detect_order_blocks(rows, as_of_index=999)
        with self.assertRaises(MarketStructureError):
            detect_order_blocks(rows, as_of_index=True)

    def test_tolerance_is_bounded(self):
        rows = make_rows([10,11,12,13,14],[8,9,10,11,12])
        with self.assertRaises(MarketStructureError): detect_trendlines(rows,tolerance_fraction=0.5)
        with self.assertRaises(MarketStructureError): confirmed_pivots(rows,left=1.5,right=1)
        with self.assertRaises(MarketStructureError): confirmed_pivots(rows,left=True,right=1)

    def test_order_block_requires_fresh_break_of_confirmed_swing(self):
        rows = make_rows(
            [10,12,15,13,12,17,16],
            [8,9,10,9,8,9,10],
            [9,11,12,12,11,10,14],
            [9.5,11.5,14,11,9,16,15],
        )
        result = detect_order_blocks(rows,pivot_left=1,pivot_right=1,lookback=3)
        bullish = [x for x in result if x["kind"] == "bullish" and x["displacement_index"] == 5]
        self.assertEqual(len(bullish), 1)
        self.assertEqual(bullish[0]["origin_index"], 4)
        self.assertFalse(bullish[0]["is_trade_signal"])

if __name__ == "__main__": unittest.main()
