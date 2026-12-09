import unittest

from mgx.mtf_candle_context import build_multi_timeframe_candle_context


def report(tf, directions, symbol="EURUSD"):
    return {
        "symbol": symbol,
        "timeframe": tf,
        "candlestick_patterns": [
            {"pattern": f"P{i}", "direction": direction}
            for i, direction in enumerate(directions)
        ],
        "data_quality": "VALID",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
    }


class MultiTimeframeCandleContextTests(unittest.TestCase):
    def test_bullish_alignment_is_only_candidate(self):
        result = build_multi_timeframe_candle_context([
            report("H1", ["BULLISH"]), report("H4", ["POTENTIALLY_BULLISH"])
        ])[0]
        self.assertEqual(result["context_state"], "BULLISH_ALIGNMENT_CANDIDATE")
        self.assertEqual(result["probability"], None)
        self.assertEqual(result["trade_signal"], "NO_TRADE")
        self.assertFalse(result["execution_allowed"])

    def test_cross_timeframe_conflict_is_explicit(self):
        result = build_multi_timeframe_candle_context([
            report("H1", ["BULLISH"]), report("H4", ["BEARISH"])
        ])[0]
        self.assertEqual(result["context_state"], "MIXED_TIMEFRAME_CONFLICT")
        self.assertEqual(result["bullish_timeframe_count"], 1)
        self.assertEqual(result["bearish_timeframe_count"], 1)

    def test_intra_timeframe_conflict_is_not_vote_counted(self):
        result = build_multi_timeframe_candle_context([
            report("H1", ["BULLISH", "BEARISH", "BULLISH"])
        ])[0]
        self.assertEqual(result["context_state"], "MIXED_TIMEFRAME_CONFLICT")
        self.assertEqual(result["conflicted_timeframe_count"], 1)

    def test_neutral_or_empty_patterns_have_no_direction(self):
        result = build_multi_timeframe_candle_context([
            report("M15", ["NEUTRAL"]), report("H1", [])
        ])[0]
        self.assertEqual(result["context_state"], "NO_DIRECTIONAL_PATTERN_EVIDENCE")

    def test_timeframes_sorted_in_canonical_order(self):
        result = build_multi_timeframe_candle_context([
            report("D1", ["BULLISH"]), report("M5", ["BULLISH"]), report("H1", ["BULLISH"])
        ])[0]
        self.assertEqual([x["timeframe"] for x in result["timeframes"]], ["M5", "H1", "D1"])

    def test_stale_timeframe_suppresses_directional_alignment(self):
        stale = report("H4", ["BULLISH"])
        stale["data_quality"] = "STALE"
        result = build_multi_timeframe_candle_context([
            report("H1", ["BULLISH"]), stale
        ])[0]
        self.assertEqual(result["context_state"], "INCOMPLETE_STALE_DATA_WAIT")
        self.assertEqual(result["stale_or_invalid_timeframe_count"], 1)

    def test_duplicate_symbol_timeframe_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_broker_terminal_symbol_timeframe"):
            build_multi_timeframe_candle_context([report("H1", []), report("H1", ["BULLISH"])])


    def test_brokers_are_never_combined_for_same_symbol_and_timeframe(self):
        broker_a = report("H1", ["BULLISH"])
        broker_a.update({"broker_server_id": "BrokerA", "terminal_instance_id": "terminal-aaaaaaaa"})
        broker_b = report("H4", ["BEARISH"])
        broker_b.update({"broker_server_id": "BrokerB", "terminal_instance_id": "terminal-bbbbbbbb"})
        result = build_multi_timeframe_candle_context([broker_a, broker_b])
        self.assertEqual(len(result), 2)
        self.assertEqual({x["broker_server_id"] for x in result}, {"BrokerA", "BrokerB"})
        self.assertEqual([x["timeframe_count"] for x in result], [1, 1])

    def test_legacy_unscoped_reports_are_separate_from_asserted_identity(self):
        legacy = report("H1", ["BULLISH"])
        identified = report("H4", ["BEARISH"])
        identified.update({"broker_server_id": "BrokerA", "terminal_instance_id": "terminal-aaaaaaaa"})
        result = build_multi_timeframe_candle_context([legacy, identified])
        self.assertEqual(len(result), 2)
        self.assertEqual(next(x for x in result if x["broker_server_id"] == "UNSCOPED_LEGACY")["identity_scope"], "LEGACY_UNSCOPED")
        self.assertEqual(next(x for x in result if x["broker_server_id"] == "BrokerA")["identity_scope"], "OPERATOR_ASSERTED_UNVERIFIED")

    def test_partial_identity_pair_rejected(self):
        item = report("H1", ["BULLISH"])
        item["broker_server_id"] = "BrokerA"
        with self.assertRaisesRegex(ValueError, "identity_pair_incomplete"):
            build_multi_timeframe_candle_context([item])

    def test_non_research_report_rejected(self):
        item = report("H1", ["BULLISH"])
        item["execution_allowed"] = True
        with self.assertRaisesRegex(ValueError, "research_only"):
            build_multi_timeframe_candle_context([item])

    def test_unknown_direction_rejected(self):
        with self.assertRaisesRegex(ValueError, "direction_invalid"):
            build_multi_timeframe_candle_context([report("H1", ["BUY_NOW"])])


if __name__ == "__main__":
    unittest.main()
