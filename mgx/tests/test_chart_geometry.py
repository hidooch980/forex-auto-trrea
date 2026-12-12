import unittest
from mgx.chart_geometry import (
    GeometryCandle, GeometryError, ScoreEvidence, LineSource, GeometryLine,
    LineStatus, BreakoutState, confirmed_pivots, build_trendline_candidates,
    detect_horizontal_zones, score_geometry_line, classify_line_break,
    classify_breakout_lifecycle,
    merge_auto_lines, build_geometry_report, STRATEGY_GEOMETRY_PROFILES,
    PivotPoint, fibonacci_levels,
)


def candles(n=30):
    rows=[]
    for i in range(n):
        base=1.1000 + (0.0004 if (i//4)%2 else -0.0004) * (i%4)
        o=base
        h=base+0.001 if i%6==2 else base+0.0002
        l=base-0.001 if i%6==4 else base-0.0002
        c=base+0.0001
        rows.append(GeometryCandle(f"2026-01-{(i//24)+1:02d}T{(i%24):02d}:00:00+00:00",o,h,l,c,100+i,"BROKER_TICK"))
    return tuple(rows)


class ChartGeometryTests(unittest.TestCase):
    def test_pivots_only_after_right_confirmation(self):
        rows=candles()
        all_pivots=confirmed_pivots(rows,left=1,right=1)
        for p in all_pivots:
            self.assertGreaterEqual(p.confirmed_index,p.index+1)
            self.assertLessEqual(p.confirmed_index,len(rows)-1)

    def test_as_of_excludes_future_confirmations(self):
        rows=candles()
        result=confirmed_pivots(rows,left=1,right=2,as_of_index=10)
        self.assertTrue(all(p.confirmed_index<=10 for p in result))

    def test_trendline_deterministic_ids_and_no_future(self):
        rows=candles()
        a=build_trendline_candidates(rows,symbol="EURUSD",timeframe="H1",as_of_index=20)
        b=build_trendline_candidates(rows,symbol="EURUSD",timeframe="H1",as_of_index=20)
        self.assertEqual([x.line_id for x in a],[x.line_id for x in b])
        self.assertTrue(all(int(x.metadata["as_of_index"])==20 for x in a))

    def test_horizontal_zone_merge(self):
        rows=candles()
        zones=detect_horizontal_zones(confirmed_pivots(rows),symbol="EURUSD",timeframe="H1",tolerance_fraction=.02)
        self.assertTrue(all(z["pivot_count"]>=2 for z in zones))

    def test_score_requires_all_evidence(self):
        score,state,missing=score_geometry_line(ScoreEvidence(valid_touches=1))
        self.assertIsNone(score)
        self.assertEqual(state,"INSUFFICIENT_DATA")
        self.assertTrue(missing)

    def test_score_caps_at_100_and_penalizes(self):
        score,state,_=score_geometry_line(ScoreEvidence(1,1,1,1,1,1,1,1,penalties=12))
        self.assertEqual((score,state),(88.0,"SCORED"))

    def test_invalid_score_rejected(self):
        with self.assertRaises(GeometryError):
            score_geometry_line(ScoreEvidence(2,1,1,1,1,1,1,1))

    def test_invalid_penalties_rejected_even_when_evidence_is_missing(self):
        for penalty in (True, -1, 101, float("nan"), "12"):
            with self.subTest(penalty=penalty):
                with self.assertRaisesRegex(GeometryError, "invalid_penalties"):
                    score_geometry_line(ScoreEvidence(valid_touches=None, penalties=penalty))

    def test_score_rejects_wrong_evidence_type(self):
        with self.assertRaisesRegex(GeometryError, "evidence_must_be_score_evidence"):
            score_geometry_line(None)

    def test_manual_line_is_preserved(self):
        manual=GeometryLine("manual-1","TRENDLINE_SUPPORT","EURUSD","H1",
            "2026-01-01T00:00:00+00:00",None,((1,1.1),(2,1.2)),.1,1.0,
            "2026-01-01T00:00:00+00:00","2026-01-01T00:00:00+00:00",
            source=LineSource.MANUAL,status=LineStatus.ACTIVE)
        self.assertIn(manual,merge_auto_lines([manual],[]))

    def test_breakout_never_becomes_trade_signal(self):
        rows=candles()
        line=GeometryLine("x","TRENDLINE_RESISTANCE","EURUSD","H1",
            rows[0].timestamp_utc,None,((0,1.0),(1,1.0)),0,1.0,
            rows[0].timestamp_utc,rows[0].timestamp_utc)
        state,notes=classify_line_break(line,rows,as_of_index=10,atr=.0001)
        self.assertIn(state,list(BreakoutState))
        self.assertTrue(notes is not None)

    def test_volume_breakout_requires_matching_explicit_volume_semantics(self):
        rows=candles()
        line=GeometryLine("x","TRENDLINE_RESISTANCE","EURUSD","H1",
            rows[0].timestamp_utc,None,((0,1.2),(1,1.2)),0,1.2,
            rows[0].timestamp_utc,rows[0].timestamp_utc)
        without_kind,_=classify_line_break(line,rows,as_of_index=10,atr=.0001,
            volume_baseline=10)
        matching_kind,_=classify_line_break(line,rows,as_of_index=10,atr=.0001,
            volume_baseline=10,volume_baseline_kind="BROKER_TICK")
        mismatched_kind,notes=classify_line_break(line,rows,as_of_index=10,atr=.0001,
            volume_baseline=10,volume_baseline_kind="REAL")
        self.assertEqual(without_kind,BreakoutState.STRONG_MOMENTUM_BREAK)
        self.assertEqual(matching_kind,BreakoutState.VOLUME_CONFIRMED_BREAK)
        self.assertEqual(mismatched_kind,BreakoutState.STRONG_MOMENTUM_BREAK)
        self.assertIn("volume_confirmation_unavailable_or_semantics_mismatch",notes)

    def test_breakout_rejects_nonfinite_line_and_volume_baseline(self):
        rows=candles()
        line=GeometryLine("x","TRENDLINE_RESISTANCE","EURUSD","H1",
            rows[0].timestamp_utc,None,((0,1.0),(1,1.0)),float("nan"),1.0,
            rows[0].timestamp_utc,rows[0].timestamp_utc)
        with self.assertRaisesRegex(GeometryError,"line_equation_must_be_finite"):
            classify_line_break(line,rows,as_of_index=10,atr=.0001)
        valid=GeometryLine("x","TRENDLINE_RESISTANCE","EURUSD","H1",
            rows[0].timestamp_utc,None,((0,1.0),(1,1.0)),0,1.0,
            rows[0].timestamp_utc,rows[0].timestamp_utc)
        with self.assertRaisesRegex(GeometryError,"volume_baseline_must_be_finite_nonnegative_number"):
            classify_line_break(valid,rows,as_of_index=10,atr=.0001,
                volume_baseline=float("nan"),volume_baseline_kind="BROKER_TICK")

    def test_horizontal_zones_reject_malformed_external_pivots(self):
        from mgx.chart_geometry import PivotPoint
        malformed=PivotPoint("HIGH",4,3,"2026-01-01T00:00:00Z",1.1)
        with self.assertRaisesRegex(GeometryError,"pivot_0_indices_invalid"):
            detect_horizontal_zones([malformed],symbol="EURUSD",timeframe="H1")

    def test_fibonacci_retracement_and_extension_levels_are_deterministic(self):
        low = PivotPoint("LOW", 2, 4, "2026-01-01T02:00:00Z", 1.0)
        high = PivotPoint("HIGH", 6, 8, "2026-01-01T06:00:00Z", 2.0)
        levels = fibonacci_levels(low, high, as_of_index=10)
        retracement = {x["ratio"]: x["price"] for x in levels if x["family"] == "RETRACEMENT"}
        extension = {x["ratio"]: x["price"] for x in levels if x["family"] == "EXTENSION"}
        self.assertAlmostEqual(retracement[0.618], 1.382)
        self.assertAlmostEqual(extension[1.618], 2.618)
        self.assertTrue(all(x["direction"] == "UP" and not x["is_trade_signal"] for x in levels))
        self.assertTrue(all(x["as_of_index"] == 10 for x in levels))

    def test_fibonacci_down_swing_projects_extensions_in_direction(self):
        high = PivotPoint("HIGH", 2, 4, "2026-01-01T02:00:00Z", 2.0)
        low = PivotPoint("LOW", 6, 8, "2026-01-01T06:00:00Z", 1.0)
        levels = fibonacci_levels(high, low, extension_ratios=(1.618,))
        extension = next(x for x in levels if x["family"] == "EXTENSION")
        self.assertAlmostEqual(extension["price"], 0.382)
        self.assertEqual(extension["direction"], "DOWN")

    def test_fibonacci_rejects_unconfirmed_or_invalid_anchors_and_ratios(self):
        low = PivotPoint("LOW", 2, 4, "2026-01-01T02:00:00Z", 1.0)
        high = PivotPoint("HIGH", 6, 8, "2026-01-01T06:00:00Z", 2.0)
        with self.assertRaisesRegex(GeometryError, "fibonacci_as_of_precedes_anchor_confirmation"):
            fibonacci_levels(low, high, as_of_index=7)
        with self.assertRaisesRegex(GeometryError, "fibonacci_anchors_must_be_chronological"):
            fibonacci_levels(high, low)
        with self.assertRaisesRegex(GeometryError, "fibonacci_ratio_out_of_range"):
            fibonacci_levels(low, high, retracement_ratios=(0.5, float("nan")))
        with self.assertRaisesRegex(GeometryError, "fibonacci_ratio_out_of_range"):
            fibonacci_levels(low, high, extension_ratios=(1.0,))
        with self.assertRaisesRegex(GeometryError, "fibonacci_ratios_must_be_unique"):
            fibonacci_levels(low, high, retracement_ratios=(0.5, 0.5))

    def test_breakout_lifecycle_confirms_retest_after_close_break(self):
        rows = (
            GeometryCandle("2026-01-01T00:00:00Z", 11.0, 11.5, 10.5, 11.0),
            GeometryCandle("2026-01-01T01:00:00Z", 11.0, 11.4, 10.6, 11.0),
            GeometryCandle("2026-01-01T02:00:00Z", 9.0, 9.5, 8.8, 9.0),
            GeometryCandle("2026-01-01T03:00:00Z", 9.2, 10.05, 9.1, 9.5),
            GeometryCandle("2026-01-01T04:00:00Z", 9.3, 9.7, 9.0, 9.2),
        )
        line = GeometryLine("res", "TRENDLINE_RESISTANCE", "EURUSD", "H1",
            rows[0].timestamp_utc, None, ((0, 10.0), (1, 10.0)), 0.0, 10.0,
            rows[0].timestamp_utc, rows[0].timestamp_utc)
        state, notes = classify_breakout_lifecycle(line, rows, as_of_index=4)
        self.assertEqual(state, BreakoutState.RETEST_CONFIRMED)
        self.assertIn("break_index:2", notes)

    def test_breakout_lifecycle_fails_when_close_reclaims_line(self):
        rows = (
            GeometryCandle("2026-01-01T00:00:00Z", 11.0, 11.5, 10.5, 11.0),
            GeometryCandle("2026-01-01T01:00:00Z", 11.0, 11.4, 10.6, 11.0),
            GeometryCandle("2026-01-01T02:00:00Z", 9.0, 9.5, 8.8, 9.0),
            GeometryCandle("2026-01-01T03:00:00Z", 10.1, 10.3, 9.8, 10.2),
            GeometryCandle("2026-01-01T04:00:00Z", 10.2, 10.4, 10.0, 10.3),
        )
        line = GeometryLine("res", "TRENDLINE_RESISTANCE", "EURUSD", "H1",
            rows[0].timestamp_utc, None, ((0, 10.0), (1, 10.0)), 0.0, 10.0,
            rows[0].timestamp_utc, rows[0].timestamp_utc)
        state, _ = classify_breakout_lifecycle(line, rows, as_of_index=4)
        self.assertEqual(state, BreakoutState.FAILED_BREAKOUT)

    def test_breakout_lifecycle_pending_expiry_and_point_in_time_cutoff(self):
        rows = (
            GeometryCandle("2026-01-01T00:00:00Z", 11.0, 11.5, 10.5, 11.0),
            GeometryCandle("2026-01-01T01:00:00Z", 11.0, 11.4, 10.6, 11.0),
            GeometryCandle("2026-01-01T02:00:00Z", 9.0, 9.5, 8.8, 9.0),
            GeometryCandle("2026-01-01T03:00:00Z", 9.2, 9.7, 9.1, 9.5),
            GeometryCandle("2026-01-01T04:00:00Z", 9.3, 9.8, 9.0, 9.2),
        )
        line = GeometryLine("res", "TRENDLINE_RESISTANCE", "EURUSD", "H1",
            rows[0].timestamp_utc, None, ((0, 10.0), (1, 10.0)), 0.0, 10.0,
            rows[0].timestamp_utc, rows[0].timestamp_utc)
        pending, _ = classify_breakout_lifecycle(line, rows, as_of_index=2)
        expired, _ = classify_breakout_lifecycle(line, rows, as_of_index=4, max_retest_bars=2)
        self.assertEqual(pending, BreakoutState.RETEST_PENDING)
        self.assertEqual(expired, BreakoutState.RETEST_EXPIRED)

    def test_breakout_lifecycle_rejects_invalid_policy(self):
        rows = candles()
        line = GeometryLine("x", "TRENDLINE_RESISTANCE", "EURUSD", "H1",
            rows[0].timestamp_utc, None, ((0, 1.0), (1, 1.0)), 0.0, 1.0,
            rows[0].timestamp_utc, rows[0].timestamp_utc)
        with self.assertRaisesRegex(GeometryError, "invalid_retest_tolerance_fraction"):
            classify_breakout_lifecycle(line, rows, retest_tolerance_fraction=float("nan"))
        with self.assertRaisesRegex(GeometryError, "max_retest_bars_must_be_positive_integer"):
            classify_breakout_lifecycle(line, rows, max_retest_bars=True)

    def test_report_and_strategy_profiles(self):
        report=build_geometry_report(candles(),symbol="EURUSD",timeframe="H1",as_of_index=20)
        self.assertFalse(report.is_trade_signal)
        self.assertTrue(report.fibonacci)
        self.assertTrue(all(not x["is_trade_signal"] for x in report.fibonacci))
        self.assertTrue(all(x["as_of_index"] == 20 for x in report.fibonacci))
        self.assertEqual(set(STRATEGY_GEOMETRY_PROFILES),{
            "SCALPING","DAY_TRADING","SWING_TRADING","POSITION_TRADING","SMART_MONEY",
            "ORDER_FLOW","BREAKOUT","REVERSAL","TREND_FOLLOWING","MEAN_REVERSION",
            "MOMENTUM","QUANTITATIVE"})

    def test_bad_ohlc_rejected(self):
        rows=list(candles())
        rows[3]=GeometryCandle(rows[3].timestamp_utc,1.2,1.1,1.0,1.15)
        with self.assertRaises(GeometryError):
            confirmed_pivots(rows)

    def test_candle_collection_rejects_non_candle_rows_without_attribute_error(self):
        rows=list(candles())
        rows[4]={"open":1.1}
        with self.assertRaisesRegex(GeometryError,"candle_4_must_be_geometry_candle"):
            confirmed_pivots(rows)

    def test_candle_volume_semantics_must_be_nonempty_text(self):
        rows=list(candles())
        rows[4]=GeometryCandle(rows[4].timestamp_utc,rows[4].open,rows[4].high,
            rows[4].low,rows[4].close,rows[4].volume," ")
        with self.assertRaisesRegex(GeometryError,"candle_4_volume_kind_must_be_nonempty_string"):
            confirmed_pivots(rows)

    def test_geometry_fraction_and_identity_inputs_fail_with_domain_errors(self):
        rows=candles()
        for value in (True, "0.01", float("nan"), -0.01, 0.06):
            with self.subTest(value=value):
                with self.assertRaisesRegex(GeometryError,"invalid_tolerance_fraction"):
                    build_trendline_candidates(rows,symbol="EURUSD",timeframe="H1",
                        tolerance_fraction=value)
                with self.assertRaisesRegex(GeometryError,"invalid_tolerance_fraction"):
                    detect_horizontal_zones([],symbol="EURUSD",timeframe="H1",
                        tolerance_fraction=value)
        for symbol,timeframe in ((None,"H1"),("EURUSD",None),(" ","H1")):
            with self.subTest(symbol=symbol,timeframe=timeframe):
                with self.assertRaisesRegex(GeometryError,"symbol_and_timeframe_required"):
                    build_trendline_candidates(rows,symbol=symbol,timeframe=timeframe)


if __name__ == "__main__":
    unittest.main()
