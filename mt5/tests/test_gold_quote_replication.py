from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

MT5 = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MT5))
import gold_quote_replication as repl
import gold_tick_trial as original


class ReplicationTests(unittest.TestCase):
    def setUp(self):
        self.rows = {day:[None] for day in repl.DATES}
        self.paths = [Path(p) for p in repl.ARCHIVES]

    def phase_report(self,trades=15):
        return {key:{sid:{"simulated_trades":trades,"active_days":5,"net_usd_per_one_oz":20-i}
                     for i,sid in enumerate(original.CANDIDATES)} for key in original.COSTS}

    def test_windows_are_new_consecutive_trading_weekdays(self):
        self.assertEqual(len(repl.SELECTION),10)
        self.assertEqual(len(repl.HOLDOUT),10)
        self.assertEqual(repl.SELECTION[0],date(2025,7,7))
        self.assertEqual(repl.HOLDOUT[-1],date(2025,8,1))
        self.assertTrue(all(d.weekday()<5 for d in repl.DATES))
        self.assertLess(max(original.EVALUATION),min(repl.SELECTION))
        self.assertFalse(set(repl.SELECTION).intersection(repl.HOLDOUT))

    def test_pinned_input_names_and_digest_checked_before_parsing(self):
        with patch.object(repl,"digest",return_value="wrong"), patch.object(repl,"read_quotes") as decode:
            with self.assertRaisesRegex(ValueError,"pinned weekly"):
                repl._load_archives(self.paths[:-1])
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                repl._load_archives(self.paths)
            decode.assert_not_called()

    def test_quote_counts_do_not_mean_holdout_was_scored(self):
        with patch.object(repl,"_load_archives",return_value=(self.rows,[])),patch.object(
                repl,"phase",return_value=self.phase_report(2)) as measure:
            result=repl.replicate(self.paths)
        self.assertEqual(measure.call_count,1)
        self.assertIsNone(result["holdout"])
        self.assertEqual(len(result["holdout_quote_rows_read_not_a_score"]),10)
        self.assertEqual(result["status"],"NO_TRADE")

    def test_bad_session_is_not_silently_removed(self):
        with patch.object(repl,"_load_archives",return_value=(self.rows,[])),patch.object(
                repl,"phase",side_effect=ValueError("test day: quote gap")) as measure:
            result=repl.replicate(self.paths)
        self.assertEqual(measure.call_args.args[-1],repl.SELECTION)
        self.assertEqual(result["reason"],"SELECTION_DATA_QUALITY_GATE")
        self.assertIsNone(result["selection"])
        self.assertIsNone(result["holdout"])
        self.assertIn("quote gap",result["data_quality_issue"])

    def test_winner_alone_can_be_vetoed(self):
        entry=self.phase_report()
        sid=original.CANDIDATES[0]
        hold={key:{sid:{"simulated_trades":14,"active_days":6,"net_usd_per_one_oz":-1}}
              for key in original.COSTS}
        with patch.object(repl,"_load_archives",return_value=(self.rows,[])),patch.object(
                repl,"phase",side_effect=[entry,hold]) as measure:
            result=repl.replicate(self.paths)
        self.assertEqual(measure.call_args.args,(self.rows,repl.HOLDOUT,sid))
        self.assertEqual(result["reason"],"HOLDOUT_VETO_NO_FALLBACK")
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["promotion_allowed"])
