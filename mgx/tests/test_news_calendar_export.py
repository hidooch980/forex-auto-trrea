import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mgx import news_calendar_export as nce

NOW = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)
FEED = [
    {"title": "FOMC Statement, Rates", "country": "USD", "date": "2026-12-16T14:00:00-05:00", "impact": "High"},
    {"title": "Retail Sales m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00", "impact": "Medium"},
    {"title": "Bank Holiday", "country": "USD", "date": "2026-12-25T00:00:00-05:00", "impact": "Holiday"},
    {"title": "CPI y/y", "country": "EUR", "date": "2026-12-17T05:00:00-05:00", "impact": "High"},
    {"title": "Naive time", "country": "USD", "date": "2026-12-17T05:00:00", "impact": "High"},
    {"title": "Low thing", "country": "USD", "date": "2026-12-17T05:00:00-05:00", "impact": "Low"},
]


class NewsCalendarExportTest(unittest.TestCase):
    def test_parse_feed_filters_and_converts_to_utc(self):
        events = nce.parse_feed(FEED, {"USD"})
        self.assertEqual([(e.time_utc.strftime("%Y-%m-%d %H:%M"), e.impact, e.title) for e in events],
                         [("2026-12-16 13:30", "MEDIUM", "Retail Sales m/m"),
                          ("2026-12-16 19:00", "HIGH", "FOMC Statement Rates")])

    def test_render_matches_strict_schema_and_window(self):
        text = nce.render(nce.parse_feed(FEED, {"USD"}), NOW - timedelta(hours=2))
        lines = text.split("\r\n")
        self.assertEqual(lines[0], "# mgx_news_calendar v1 generated_utc=2026-12-16 17:00 source=forexfactory_weekly_json")
        self.assertEqual(lines[1], "time_utc,currency,impact,title")
        text.encode("ascii")
        self.assertEqual(nce.evaluate(text, NOW), nce.Verdict(True, "OK_ROWS_2", True, False))
        # 61 min before the high-impact event: outside the -60 min window.
        self.assertFalse(nce.evaluate(text, NOW - timedelta(minutes=61)).high)
        self.assertTrue(nce.evaluate(text, NOW + timedelta(minutes=30)).high)
        self.assertFalse(nce.evaluate(text, NOW + timedelta(minutes=31)).high)

    def test_stale_future_and_bad_files_are_no_data(self):
        text = nce.render(nce.parse_feed(FEED, {"USD"}), NOW - timedelta(days=8, minutes=1))
        self.assertEqual(nce.evaluate(text, NOW).why, "STALE")
        text = nce.render([], NOW + timedelta(hours=2))
        self.assertEqual(nce.evaluate(text, NOW).why, "GENERATED_IN_FUTURE")
        good = nce.render(nce.parse_feed(FEED, {"USD"}), NOW)
        self.assertEqual(nce.evaluate(good.replace("time_utc,", "time,"), NOW).why, "BAD_HEADER")
        self.assertEqual(nce.evaluate("hello\r\n", NOW).why, "BAD_MAGIC")
        for bad_row in ("2026-12-16 19:00,USD,HIGH", "2026-12-16 25:00,USD,HIGH,x", "2026-12-16 19:00,usd,HIGH,x",
                        "2026-12-16 19:00,USD,High,x", "2026-12-16 19:00,USD,HIGH,", "2026-12-16T19:00,USD,HIGH,x"):
            self.assertEqual(nce.evaluate(good + bad_row + "\r\n", NOW).why, "BAD_ROW_3", bad_row)

    def test_empty_valid_file_is_data_not_a_window(self):
        self.assertEqual(nce.evaluate(nce.render([], NOW), NOW), nce.Verdict(True, "OK_ROWS_0", False, False))

    def test_main_writes_atomically_from_saved_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "feed.json"
            src.write_text(json.dumps(FEED), encoding="utf-8")
            out = Path(tmp) / "MGX" / "news_calendar.csv"
            self.assertEqual(nce.main(["--input", str(src), "--output", str(out)]), 0)
            self.assertTrue(nce.evaluate(out.read_text(encoding="ascii"), datetime.now(timezone.utc)).ok)
            src.write_text("{}", encoding="utf-8")
            before = out.read_bytes()
            self.assertEqual(nce.main(["--input", str(src), "--output", str(out)]), 2)
            self.assertEqual(out.read_bytes(), before)

    def test_ea_and_python_share_constants(self):
        ea = (Path(__file__).resolve().parents[2] / "mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
        self.assertIn('#define MGX_NEWS_HEADER      "%s"' % nce.HEADER, ea)
        self.assertIn('#define MGX_NEWS_MAGIC       "%s"' % nce.MAGIC, ea)
        self.assertIn("#define MGX_NEWS_MAX_ROWS    %d" % nce.MAX_ROWS, ea)
        self.assertIn("#define MGX_NEWS_MAX_AGE_SEC %d" % int(nce.MAX_AGE.total_seconds()), ea)
        self.assertIn("dt>=-3600 && dt<=1800", ea)
        self.assertIn("dt>=-900 && dt<=900", ea)


if __name__ == "__main__":
    unittest.main()
