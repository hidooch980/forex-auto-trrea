from datetime import date
import gzip
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

MT5 = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MT5))
import gold_tick_trial as lab


class QuoteTrialTests(unittest.TestCase):
    def test_long_uses_ask_entry_bid_exit_and_adverse_slippage(self):
        ticks=[lab.Quote(1200,3000,3000.06),lab.Quote(1250,3000,3000.07),
               lab.Quote(1600,3002,3002.07)]
        close,pnl,reason=lab.quote_trade(ticks,[x.ms for x in ticks],1000,"UP",1,.02,.03)
        self.assertEqual((close,reason),(1600,"TARGET"))
        self.assertAlmostEqual(pnl,1.86)

    def test_short_uses_bid_entry_ask_exit_and_adverse_slippage(self):
        ticks=[lab.Quote(1250,3000,3000.07),lab.Quote(1600,2998,2998.07)]
        close,pnl,reason=lab.quote_trade(ticks,[x.ms for x in ticks],1000,"DOWN",1,.02,.03)
        self.assertEqual((close,reason),(1600,"TARGET"))
        self.assertAlmostEqual(pnl,1.86)

    def test_expensive_or_missing_entry_not_filled(self):
        for quotes in ([lab.Quote(8000,3000,3000.05)],[lab.Quote(1250,3000,3000.5)]):
            self.assertIsNone(lab.quote_trade(quotes,[q.ms for q in quotes],1000,"UP",1,.02,.03))

    def test_intratrade_gap_invalidates_session(self):
        ticks=[lab.Quote(1250,3000,3000.05),lab.Quote(40000,3003,3003.05)]
        with self.assertRaisesRegex(ValueError,"gap"):
            lab.quote_trade(ticks,[x.ms for x in ticks],1000,"UP",1,.02,.03)

    def test_tick_exactly_at_bar_boundary_is_in_next_bar(self):
        day=date(2025,5,12)
        bars=lab.closed_bars([lab.Quote(299999,3000,3000.2),lab.Quote(300000,3006,3006.2)],day)
        self.assertEqual(bars[300000]["close"],3000.1)
        self.assertEqual(bars[600000]["open"],3006.1)

    def test_archive_rejects_crossed_quotes_and_out_of_order_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"quotes.csv.gz"
            for bad in ("2025-05-12 12:00:00.500,2999,3000", "2025-05-12 12:00:00.001,3001,3000"):
                with gzip.open(p,"wt") as f:
                    f.write("timestamp,ask,bid\n2025-05-12 12:00:00.100,3001,3000\n"+bad+"\n")
                with self.assertRaises(ValueError):
                    lab.read_quotes(p)

    def test_no_candidate_no_holdout_scoring(self):
        outcomes={k:{sid:{"simulated_trades":8,"active_days":5,"net_usd_per_one_oz":8}
                     for sid in lab.CANDIDATES} for k in lab.COSTS}
        paths=[Path("one"),Path("two"),Path("three")]
        payload=[({d:[] for d in lab.SELECTION},1),
                 ({d:[] for d in lab.EVALUATION[:2]},1),
                 ({d:[] for d in lab.EVALUATION[2:]},1)]
        with patch.object(lab,"digest",return_value="x"),patch.object(lab,"read_quotes",side_effect=payload),patch.object(
                lab,"phase",return_value=outcomes) as compute:
            report=lab.historical_trial(paths,"fixture")
        self.assertEqual(compute.call_count,1)
        self.assertEqual(report["status"],"NO_TRADE")
        self.assertIsNone(report["holdout"])
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["news_filter_verified"])

    def test_holdout_only_one_candidate_and_no_fallback(self):
        outcomes={k:{sid:{"simulated_trades":13,"active_days":5,"net_usd_per_one_oz":float(20-i)}
                     for i,sid in enumerate(lab.CANDIDATES)} for k in lab.COSTS}
        winner=lab.CANDIDATES[0]
        hold={k:{winner:{"simulated_trades":13,"active_days":5,"net_usd_per_one_oz":-1.0}} for k in lab.COSTS}
        payload=[({d:[] for d in lab.SELECTION},1),({d:[] for d in lab.EVALUATION[:2]},1),
                 ({d:[] for d in lab.EVALUATION[2:]},1)]
        with patch.object(lab,"digest",return_value="x"),patch.object(lab,"read_quotes",side_effect=payload),patch.object(
                lab,"phase",side_effect=[outcomes,hold]) as compute:
            report=lab.historical_trial([Path("one"),Path("two"),Path("three")],"fixture")
        self.assertEqual(compute.call_args.args[-1],winner)
        self.assertEqual(report["selected_for_holdout"],winner)
        self.assertEqual(report["reason"],"HOLDOUT_VETO_NO_FALLBACK")
        self.assertFalse(report["promotion_allowed"])

    def test_digest_mismatch_rejected_before_decode(self):
        paths=[Path("one"),Path("two"),Path("three")]
        expected={p.name:"expected" for p in paths}
        with patch.object(lab,"digest",return_value="wrong"), patch.object(lab,"read_quotes") as decode:
            with self.assertRaisesRegex(ValueError,"digest"):
                lab.historical_trial(paths,"fixture",expected_hashes=expected)
            decode.assert_not_called()
