import contextlib
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest

from mgx.consensus import ConsensusEngine, ReferenceRiskGate
from mgx.consensus.shadow import load_news_csv, main, run_shadow, select_series
from mgx.consensus.synthetic import resample, staircase
from mgx.consensus.voters import default_voters
from mgx.mt5_ohlc_ingest import EXPECTED_FIELDS, load_closed_ohlc_csv

UTC = timezone.utc
UP = [3.0, 3.0, 2.4, 2.4, -2.1, -2.1, -1.8, 2.7, 3.0, 2.4, -2.1, -1.8]
SPAN = {"M15": 900, "H1": 3600, "H4": 14400}


def multi_timeframe(count, start=datetime(2026, 1, 5, tzinfo=UTC)):
    m15 = staircase(count, start, UP)
    return {"M15": m15, "H1": resample(m15, "M15", "H1"), "H4": resample(m15, "M15", "H4")}


def export_rows(series, symbol="XAUUSD", broker="BrokerA-Demo01"):
    rows = []
    for timeframe, candles in series.items():
        for c in candles:
            opened = datetime.fromisoformat(c.timestamp_utc.replace("Z", "+00:00"))
            closed = (opened + timedelta(seconds=SPAN[timeframe])).isoformat().replace("+00:00", "Z")
            rows.append({
                "schema_version": "2", "source": "MT5_TERMINAL", "broker_server_id": broker,
                "terminal_instance_id": "terminal-12345678", "symbol": symbol, "timeframe": timeframe,
                "bar_open_utc": c.timestamp_utc, "server_utc_offset_seconds": "0",
                "offset_evidence_ref": "synthetic-test-fixture", "offset_verified_at_utc": "2026-01-01T00:00:00Z",
                "offset_valid_from_utc": "2026-01-01T00:00:00Z", "offset_valid_until_utc": "2027-01-01T00:00:00Z",
                "open": "%.2f" % c.open, "high": "%.2f" % c.high, "low": "%.2f" % c.low,
                "close": "%.2f" % c.close, "tick_volume": "100", "volume_kind": "BROKER_TICK",
                "bar_closed": "true", "captured_at_utc": closed})
    return rows


def write_csv(path, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXPECTED_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


class ShadowRunTests(unittest.TestCase):
    def engine(self):
        return ConsensusEngine(ReferenceRiskGate(), default_voters())

    def test_run_is_deterministic_and_counts_every_decision(self):
        series = multi_timeframe(3000)
        first = run_shadow(series, self.engine(), assumed_spread_points=25.0, warmup_bars=2900)
        second = run_shadow(series, self.engine(), assumed_spread_points=25.0, warmup_bars=2900)
        self.assertEqual(first.summary, second.summary)
        self.assertEqual([d.decision_id for d in first.decisions], [d.decision_id for d in second.decisions])
        self.assertEqual(first.summary.decisions, 101)
        self.assertEqual(sum(first.summary.actions.values()), 101)

    def test_truncating_future_data_does_not_change_earlier_decisions(self):
        full = run_shadow(multi_timeframe(3000), self.engine(), assumed_spread_points=25.0, warmup_bars=2900)
        short = run_shadow(multi_timeframe(2950), self.engine(), assumed_spread_points=25.0, warmup_bars=2900)
        self.assertEqual(short.summary.decisions, 51)
        self.assertEqual([d.decision_id for d in short.decisions],
                         [d.decision_id for d in full.decisions[:51]])

    def test_without_spread_or_news_everything_is_blocked_and_nothing_enters(self):
        run = run_shadow(multi_timeframe(3000), self.engine(), warmup_bars=2900)
        self.assertEqual(set(run.summary.actions), {"NO_TRADE"})
        self.assertEqual(set(run.summary.reasons), {"BLOCKED_BY_CONTEXT"})
        self.assertIn("BLOCK:SPREAD_UNKNOWN", run.summary.voter_stances["spread_liquidity"])
        self.assertIn("BLOCK:NEWS_DATA_MISSING", run.summary.voter_stances["news_window"])
        self.assertIsNone(run.summary.assumed_spread_points)

    def test_summary_has_no_profit_fields_and_says_so(self):
        run = run_shadow(multi_timeframe(3000), self.engine(), warmup_bars=2990)
        fields = set(run.summary.__dict__)
        self.assertFalse({"pnl", "profit", "net_profit", "win_rate", "sharpe"} & fields)
        self.assertIn("not a G3 result", run.summary.note)
        self.assertTrue(all(not d.execution_allowed for d in run.decisions))

    def test_missing_timeframe_is_refused(self):
        series = multi_timeframe(3000)
        del series["H4"]
        with self.assertRaises(ValueError):
            run_shadow(series, self.engine())


class LoaderAndCliTests(unittest.TestCase):
    def test_loader_roundtrip_and_symbol_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bars.csv"
            write_csv(path, export_rows(multi_timeframe(1500)))
            grouped = load_closed_ohlc_csv(path)
            series = select_series(grouped, "xauusd", ("M15", "H1", "H4"))
            self.assertEqual(set(series), {"M15", "H1", "H4"})
            self.assertEqual(len(series["M15"]), 1500)
            with self.assertRaises(ValueError):
                select_series(grouped, "EURUSD", ("M15",))

    def test_two_sources_for_one_symbol_are_not_merged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bars.csv"
            series = multi_timeframe(1500)
            write_csv(path, export_rows(series) + export_rows({"M15": series["M15"]}, broker="BrokerB-Demo02"))
            with self.assertRaises(ValueError):
                select_series(load_closed_ohlc_csv(path), "XAUUSD", ("M15",))

    def test_cli_without_data_reports_nothing_was_run(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Nothing was run", err.getvalue())

    def test_cli_writes_summary_and_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            path, audit = Path(folder) / "bars.csv", Path(folder) / "audit.jsonl"
            write_csv(path, export_rows(multi_timeframe(3000)))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--ohlc-csv", str(path), "--symbol", "XAUUSD", "--assumed-spread-points", "25",
                             "--audit-jsonl", str(audit)])
            self.assertEqual(code, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["assumed_spread_points"], 25.0)
            rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertGreater(len(rows), summary["decisions"] * 8)
            self.assertTrue(all(r["execution_allowed"] is False for r in rows))

    def test_news_csv_loader_skips_cancelled_events(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "news.csv"
            path.write_text(
                "event_id,currency,impact,release_at_utc,status\n"
                "A,USD,HIGH,2026-03-10T13:30:00Z,SCHEDULED\n"
                "B,USD,HIGH,2026-03-11T13:30:00Z,CANCELLED\n", encoding="utf-8")
            events = load_news_csv(path)
            self.assertEqual([e.event_id for e in events], ["A"])
            self.assertEqual(events[0].release_at_utc, datetime(2026, 3, 10, 13, 30, tzinfo=UTC))


if __name__ == "__main__":
    unittest.main()
