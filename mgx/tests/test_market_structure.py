import unittest
from mgx.market_structure import Candle, MarketStructureError, confirmed_pivots, detect_order_blocks, detect_trendlines, detect_structure_breaks, detect_fair_value_gaps, validate_candles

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

    def test_bos_uses_only_previously_confirmed_pivot_and_is_research_only(self):
        rows = make_rows(
            [10, 12, 15, 13, 16, 14, 12, 11],
            [8, 9, 10, 9, 12, 10, 8, 7],
            [9, 11, 12, 12, 14, 13, 11, 9],
            [9.5, 11.5, 14, 12, 15.5, 13, 9, 8],
        )
        events = detect_structure_breaks(rows, left=1, right=1, as_of_index=4)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "BOS")
        self.assertEqual(events[0]["direction"], "BULLISH")
        self.assertEqual(events[0]["pivot_index"], 2)
        self.assertEqual(events[0]["pivot_confirmed_index"], 3)
        self.assertEqual(events[0]["as_of_index"], 4)
        self.assertFalse(events[0]["is_trade_signal"])

    def test_structure_breaks_reject_future_or_invalid_cutoff(self):
        rows = make_rows([10, 12, 15, 13, 16], [8, 9, 10, 9, 12])
        with self.assertRaisesRegex(MarketStructureError, "as_of_index"):
            detect_structure_breaks(rows, left=1, right=1, as_of_index=5)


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


    def test_fvg_detects_bullish_and_bearish_three_candle_gaps(self):
        bullish = make_rows(
            [10, 13, 15, 16, 16], [8, 11, 12, 14, 14],
            [9, 12, 13, 15, 15], [9.5, 12.5, 14.5, 15.5, 15.5],
        )
        events = detect_fair_value_gaps(bullish, as_of_index=4)
        self.assertTrue(any(x["kind"] == "bullish" and x["formation_index"] == 2 for x in events))
        bearish = make_rows(
            [12, 9, 9, 9, 9], [10, 7, 7, 7, 7],
            [11, 8, 8, 8, 8], [11.5, 8.5, 8.5, 8.5, 8.5],
        )
        bearish_events = detect_fair_value_gaps(bearish, as_of_index=4)
        self.assertTrue(any(x["kind"] == "bearish" and x["formation_index"] == 2 for x in bearish_events))
        self.assertTrue(all(x["is_trade_signal"] is False for x in events + bearish_events))

    def test_fvg_lifecycle_does_not_read_beyond_as_of_cutoff(self):
        rows = make_rows(
            [10, 13, 15, 16, 16, 16], [8, 11, 12, 14, 14, 9],
            [9, 12, 13, 15, 15, 10], [9.5, 12.5, 14.5, 15.5, 15.5, 9.5],
        )
        historical = detect_fair_value_gaps(rows, as_of_index=3)
        candidate = next(x for x in historical if x["kind"] == "bullish" and x["formation_index"] == 2)
        self.assertEqual(candidate["status"], "unmitigated")
        latest = detect_fair_value_gaps(rows)
        later = next(x for x in latest if x["kind"] == "bullish" and x["formation_index"] == 2)
        self.assertEqual(later["status"], "invalidated")

    def test_fvg_rejects_bad_cutoff_and_threshold(self):
        rows = make_rows([10, 13, 15, 16, 16], [8, 11, 12, 14, 14])
        with self.assertRaises(MarketStructureError):
            detect_fair_value_gaps(rows, as_of_index=True)
        with self.assertRaises(MarketStructureError):
            detect_fair_value_gaps(rows, min_gap_fraction=float("nan"))

if __name__ == "__main__": unittest.main()
