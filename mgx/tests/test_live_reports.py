from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from mgx.live_reports import build_live_market_report
from mgx.phase3_runtime import Phase3Journal


class LiveMarketReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "journal.sqlite3")
        self.now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.temp.cleanup()

    def add_quote(self, symbol="EURUSD", seconds_ago=1, bid=1.1, ask=1.1002,
                  source="MT5_TERMINAL", server="Demo-Server", capture="POLL_LATEST"):
        received = self.now - timedelta(seconds=seconds_ago)
        source_time = received - timedelta(milliseconds=200)
        payload = {
            "schema_version": "2", "source": source, "broker_server": server,
            "symbol": symbol, "bid": bid, "ask": ask,
            "source_time_utc": source_time.isoformat().replace("+00:00", "Z"),
            "received_utc": received.isoformat().replace("+00:00", "Z"),
            "capture_mode": capture, "quality": "VALID",
            "volume_semantics": "source_value_only_not_assumed_exchange_volume",
        }
        self.journal.append(
            event_id=f"quote-{self.journal.count+1}", event_type="market_data_quote",
            subject_id=f"{server}:{symbol}", actor_ref="test",
            recorded_at_utc=received.isoformat().replace("+00:00", "Z"),
            idempotency_key=f"quote-key-{self.journal.count+1}", payload=payload,
        )

    def test_fresh_quotes_reported_with_spread_and_execution_locked(self):
        self.add_quote()
        report = build_live_market_report(
            self.journal, now_utc=self.now.isoformat(), max_age_seconds=30
        )
        self.assertEqual(report["status"], "LIVE_QUOTES_AVAILABLE")
        self.assertEqual(report["summary"]["fresh_symbols"], 1)
        self.assertAlmostEqual(report["quotes"][0]["spread"], 0.0002)
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["analysis"]["trade_signal"], "NO_TRADE")
        self.assertEqual(report["analysis"]["trend"], "NOT_ASSESSED")

    def test_stale_quote_never_reported_as_live(self):
        self.add_quote(seconds_ago=90)
        report = build_live_market_report(
            self.journal, now_utc=self.now.isoformat(), max_age_seconds=30
        )
        self.assertEqual(report["status"], "NO_FRESH_QUOTES")
        self.assertEqual(report["summary"]["stale_symbols"], 1)

    def test_latest_quote_per_source_and_symbol_wins(self):
        self.add_quote(bid=1.1, ask=1.1002, seconds_ago=10)
        self.add_quote(bid=1.2, ask=1.2003, seconds_ago=2)
        report = build_live_market_report(self.journal, now_utc=self.now.isoformat())
        self.assertEqual(len(report["quotes"]), 1)
        self.assertEqual(report["quotes"][0]["bid"], 1.2)

    def test_invalid_journal_interface_fails_closed(self):
        class BadJournal:
            def verify(self):
                return False
        with self.assertRaisesRegex(ValueError, "journal_integrity"):
            build_live_market_report(BadJournal(), now_utc=self.now.isoformat())

    def test_age_and_timestamp_validation(self):
        with self.assertRaisesRegex(ValueError, "max_age"):
            build_live_market_report(self.journal, now_utc=self.now.isoformat(), max_age_seconds=0)
        with self.assertRaisesRegex(ValueError, "now_utc"):
            build_live_market_report(self.journal, now_utc="not-a-time")


if __name__ == "__main__":
    unittest.main()
