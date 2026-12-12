from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

MT5 = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MT5))
from gold_research import scan, synthetic_report
FIXTURE = MT5 / "fixtures" / "v4-gold-chart" / "synthetic.json"


class GoldResearchTests(unittest.TestCase):
    def setUp(self):
        self.raw = FIXTURE.read_bytes()
        self.cases = json.loads(self.raw)["cases"]

    def test_examples_recognize_each_candidate_and_abstention(self):
        for case, expected in zip(self.cases, ("RANGE_BREAKOUT","TREND_PULLBACK","RANGE_REENTRY",None), strict=True):
            with self.subTest(expected=expected):
                _, report = scan(case)
                self.assertEqual([x["id"] for x in report["candidate_patterns"]], [expected] if expected else [])
                self.assertFalse(report["execution_allowed"])
                self.assertFalse(report["promotion_allowed"])
        self.assertEqual(scan(self.cases[-1])[1]["reasons"],["NEWS_BLOCKED_OR_UNKNOWN"])

    def test_reflection_detects_downward_versions(self):
        for case in self.cases[:3]:
            reflected = deepcopy(case)
            for b in reflected["bars"]:
                o,h,l,c = (b[k] for k in ("open","high","low","close"))
                b.update(open=4000-o,high=4000-l,low=4000-h,close=4000-c)
            _, report = scan(reflected)
            self.assertEqual(len(report["candidate_patterns"]),1)
            self.assertEqual(report["candidate_patterns"][0]["direction"],"DOWN")

    def test_current_candle_does_not_move_its_own_reference(self):
        case = self.cases[0]
        _, original = scan(case)
        case["bars"][-1]["high"] = 2200
        _, changed = scan(case)
        for key in ("range_support","range_resistance","previous_atr","pullback_reference"):
            self.assertEqual(original[key],changed[key])
        self.assertEqual(changed["candidate_patterns"][0]["reference_level"],2000.72)

    def test_cost_news_session_and_stale_gates(self):
        for overrides,reason in (
            ({"cost_usd_per_oz":None},"EXCESSIVE_OR_UNKNOWN_COST_OR_FLAT_VOLATILITY"),
            ({"cost_usd_per_oz":99},"EXCESSIVE_OR_UNKNOWN_COST_OR_FLAT_VOLATILITY"),
            ({"window_status":"UNKNOWN"},"SESSION_CLOSED_OR_UNKNOWN"),
            ({"news_status":"BLOCKED"},"NEWS_BLOCKED_OR_UNKNOWN"),
            ({"as_of_utc":"2025-02-03T14:45:00Z"},"STALE_BARS"),
        ):
            _,r=scan({**self.cases[0],**overrides})
            self.assertEqual(r["status"],"NO_TRADE")
            self.assertIn(reason,r["reasons"])
            self.assertEqual(r["candidate_patterns"],[])

    def test_non_gold_and_wrong_timeframes_refused(self):
        for overrides in ({"symbol":"XAUUSDm"},{"symbol":"EURUSD"},{"timeframe":"M1"},{"cost_usd_per_oz":True}):
            with self.assertRaises(ValueError):
                scan({**self.cases[0],**overrides})

    def test_future_gap_timestamp_or_bad_geometry_refused(self):
        for edit in (
            lambda c: c.update(as_of_utc="2025-02-03T14:39:59Z"),
            lambda c: c["bars"][2].update(close_utc=c["bars"][1]["close_utc"]),
            lambda c: c["bars"][2].update(close_utc="2025-02-03T13:07:00Z"),
            lambda c: c["bars"][2].update(high=1),
            lambda c: c["bars"][2].update(high=float("inf")),
        ):
            case = deepcopy(self.cases[0]); edit(case)
            with self.assertRaises(ValueError):
                scan(case)

    def test_html_svg_labels_sample_and_has_no_network_or_script(self):
        a,b = synthetic_report(self.raw)
        self.assertEqual(a.count("<svg "),4)
        self.assertIn("همهٔ کندل‌ها ساختگی‌اند",a)
        self.assertIn("عدم معامله",a)
        self.assertNotIn("<script",a)
        self.assertNotIn("https://",a)
        self.assertEqual((a,b),synthetic_report(self.raw))

    def test_cli_writes_new_report_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"report.html"
            cmd=[sys.executable,str(MT5/"gold_research.py"),"--fixture",str(FIXTURE),"--html",str(output)]
            first=subprocess.run(cmd,capture_output=True,check=True)
            data=json.loads(first.stdout)
            self.assertEqual(data[-1]["status"],"NO_TRADE")
            original=output.read_bytes()
            second=subprocess.run(cmd,capture_output=True)
            self.assertEqual(second.returncode,2)
            self.assertEqual(output.read_bytes(),original)
