import unittest
from unittest.mock import patch

from mgx.gfimac import FreshnessPolicy
from mgx.market_board_service import MarketBoardServiceError, build_persisted_market_board
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot


AS_OF = "2026-12-05T10:40:00Z"


def empty_snapshot(symbol, asset_class, market_scope, categories):
    return PersistedEvidenceSnapshot(
        symbol=symbol, asset_class=asset_class, market_scope=market_scope,
        as_of_utc=AS_OF, requested_categories=categories,
        record_ids=(), records=(), source_ids=(), source_revisions=(),
        source_health_states=(), fusion=None, disposition="INSUFFICIENT_DATA",
        reasons=("no_persisted_records_match_requested_scope",),
    )


class MarketBoardServiceTests(unittest.TestCase):
    def setUp(self):
        self.ohlc = FreshnessPolicy("ohlc_candles", 3600)
        self.news = FreshnessPolicy("news_event", 86400)

    @patch("mgx.market_board_service.build_persisted_evidence_snapshot")
    def test_builds_both_snapshots_for_each_explicit_symbol(self, intake):
        intake.side_effect = lambda store, *, symbol, asset_class, market_scope, categories, policies, as_of_utc: empty_snapshot(
            symbol, asset_class, market_scope, categories
        )
        report = build_persisted_market_board(
            object(), instruments=(("EURUSD", "FX", "SPOT"), ("XAUUSD", "METAL", "CFD")),
            as_of_utc=AS_OF, ohlc_freshness=self.ohlc, news_freshness=self.news,
        )
        self.assertEqual(report.requested_symbol_count, 2)
        self.assertEqual(report.blocked_symbol_count, 2)
        self.assertEqual(intake.call_count, 4)
        calls = [call.kwargs for call in intake.call_args_list]
        self.assertEqual(calls[0]["categories"], ("ohlc_candles",))
        self.assertEqual(calls[1]["categories"], ("news_event", "economic_event"))
        self.assertEqual(calls[0]["as_of_utc"], calls[1]["as_of_utc"])

    def test_requires_explicit_nonempty_universe(self):
        with self.assertRaises(MarketBoardServiceError):
            build_persisted_market_board(
                object(), instruments=(), as_of_utc=AS_OF,
                ohlc_freshness=self.ohlc, news_freshness=self.news,
            )

    def test_rejects_duplicate_symbol_scope(self):
        with self.assertRaises(MarketBoardServiceError):
            build_persisted_market_board(
                object(), instruments=(("EURUSD", "FX", "SPOT"), ("EURUSD", "FX", "SPOT")),
                as_of_utc=AS_OF, ohlc_freshness=self.ohlc, news_freshness=self.news,
            )

    def test_requires_explicit_freshness_policies(self):
        with self.assertRaises(MarketBoardServiceError):
            build_persisted_market_board(
                object(), instruments=(("EURUSD", "FX", "SPOT"),),
                as_of_utc=AS_OF, ohlc_freshness=FreshnessPolicy("other", 60),
                news_freshness=self.news,
            )

    def test_rejects_unspecified_market_scope(self):
        with self.assertRaises(MarketBoardServiceError):
            build_persisted_market_board(
                object(), instruments=(("EURUSD", "FX", "UNSPECIFIED"),),
                as_of_utc=AS_OF, ohlc_freshness=self.ohlc, news_freshness=self.news,
            )


if __name__ == "__main__":
    unittest.main()
