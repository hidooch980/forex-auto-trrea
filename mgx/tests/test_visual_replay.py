import unittest
from datetime import datetime, timezone

from mgx.capability_adapters import MarketResearchContext
from mgx.orchestrator import ResearchRequest
from mgx.visual_contracts import VisualContractError
from mgx.visual_replay import build_replay_report


class ReplayTests(unittest.TestCase):
    def make_request(self):
        start = 1765000000
        closes = [100, 101, 102, 101, 100, 99, 98, 99, 100, 101, 102, 103,
                  102, 101, 100, 99, 98, 99, 100, 101, 102, 103]
        bars = tuple({
            "time": start + i * 3600, "open": value - .2,
            "high": value + .6, "low": value - .6, "close": value,
            "tick_volume": 100 + i,
        } for i, value in enumerate(closes))
        as_of = datetime.fromtimestamp(
            bars[-1]["time"], tz=timezone.utc
        ).isoformat().replace("+00:00", "Z")
        context = MarketResearchContext(
            market_source_id="source-replay", market_dataset_id="dataset-replay",
            closed_bars=bars, news_dataset_id="news-replay", news_articles=tuple(),
            market_data_max_age_seconds=200000, expected_interval_seconds=3600,
        )
        return ResearchRequest("replay-1", "EURUSD", "FX", as_of, market_context=context)

    def test_each_frame_contains_only_prefix_bars(self):
        report = build_replay_report(
            self.make_request(), symbol="EURUSD", timeframe="H1",
            start_index=4, end_index=8,
        )
        self.assertEqual(len(report.frames), 5)
        self.assertEqual(report.future_bar_access_count, 0)
        for frame in report.frames:
            self.assertEqual(frame.available_bar_count, frame.frame_index + 1)
            self.assertEqual(
                frame.chart_view.evidence[0].record_ids,
                tuple(f"bar-{i}" for i in range(frame.frame_index + 1)),
            )
            self.assertEqual(frame.chart_view.as_of_utc, frame.as_of_utc)

    def test_replay_is_deterministic(self):
        request = self.make_request()
        a = build_replay_report(
            request, symbol="EURUSD", timeframe="H1", start_index=5, end_index=7,
        )
        b = build_replay_report(
            request, symbol="EURUSD", timeframe="H1", start_index=5, end_index=7,
        )
        self.assertEqual(a, b)
        self.assertEqual(a.transitions, b.transitions)

    def test_transition_diff_reports_new_confirmed_geometry(self):
        report = build_replay_report(
            self.make_request(), symbol="EURUSD", timeframe="H1",
            start_index=4, end_index=8,
        )
        self.assertTrue(report.transitions)
        self.assertTrue(any(change.change_type == "ADDED" for change in report.transitions))
        self.assertTrue(all(change.frame_index > report.start_index for change in report.transitions))
        self.assertTrue(all(change.current_geometry_digest for change in report.transitions
                            if change.change_type != "REMOVED"))

    def test_rejects_invalid_range(self):
        with self.assertRaisesRegex(VisualContractError, "range_invalid"):
            build_replay_report(
                self.make_request(), symbol="EURUSD", timeframe="H1",
                start_index=9, end_index=8,
            )


if __name__ == "__main__":
    unittest.main()
