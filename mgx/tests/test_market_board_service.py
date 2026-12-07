import unittest

import tempfile
from pathlib import Path

from mgx.gfimac import CostClass, DataRecord, DataStatus, SourceContract, SourceStatus
from mgx.integrated_store import MGXIntegratedStore
from mgx.provider_adapter import ProviderBatch, ProviderRequest
from mgx.source_health import ObservationOutcome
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



class MarketBoardSQLiteIntegrationTests(unittest.TestCase):
    def test_builds_board_from_real_sqlite_provider_journal(self):
        as_of = "2026-12-05T10:00:00Z"
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "mgx.sqlite3"
            store = MGXIntegratedStore.create_new(database)
            contract = SourceContract(
                source_id="ohlc-feed",
                provider_name="Reviewed OHLC Fixture",
                source_type="market_data",
                official_url="https://example.test/ohlc",
                data_categories=("ohlc_candles", "news_event", "economic_event"),
                terms_reference="https://example.test/terms",
                cost_class=CostClass.FREE,
                rate_limit_reference="fixture-only",
                coverage=("EURUSD",),
                auth_method="none",
                update_cadence_seconds=600,
                status=SourceStatus.REVIEWED,
                reviewed_at_utc="2026-12-05T09:50:00Z",
            )
            store.sources.register(
                contract, event_id="source-register-1", actor_ref="test",
                recorded_at_utc="2026-12-05T09:50:01Z",
                idempotency_key="source-register-idem-1",
            )
            store.sources.observe(
                source_id="ohlc-feed", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-05T09:59:45Z", latency_ms=25,
                event_id="source-health-1", actor_ref="test",
                recorded_at_utc="2026-12-05T09:59:46Z",
                idempotency_key="source-health-idem-1",
            )

            candles = (
                ("2026-12-05T09:35:00Z", 1.1000, 1.1010, 1.0990, 1.1005),
                ("2026-12-05T09:40:00Z", 1.1005, 1.1020, 1.1000, 1.1015),
                ("2026-12-05T09:45:00Z", 1.1015, 1.1025, 1.1005, 1.1010),
                ("2026-12-05T09:50:00Z", 1.1010, 1.1015, 1.0995, 1.1000),
                ("2026-12-05T09:55:00Z", 1.1000, 1.1020, 1.0998, 1.1018),
            )
            records = tuple(
                DataRecord(
                    record_id=f"eurusd-m5-{index}",
                    source_id="ohlc-feed",
                    source_version="v1",
                    symbol="EURUSD",
                    asset_class="FX",
                    category="ohlc_candles",
                    event_time_utc=timestamp,
                    receive_time_utc="2026-12-05T09:59:30Z",
                    processing_time_utc="2026-12-05T09:59:40Z",
                    timezone_name="UTC",
                    value={"open": op, "high": high, "low": low, "close": close, "volume": 0.0},
                    unit="price",
                    quality_status=DataStatus.VALID,
                    confidence_metadata={"timeframe": "M5"},
                    version="1",
                    market_scope="SPOT",
                    rights_basis="LICENSED",
                )
                for index, (timestamp, op, high, low, close) in enumerate(candles, start=1)
            )
            request = ProviderRequest(
                request_id="eurusd-m5-request",
                symbol="EURUSD",
                asset_class="FX",
                category="ohlc_candles",
                market_scope="SPOT",
                as_of_utc=as_of,
                max_age_seconds=3600,
            )
            batch = ProviderBatch(
                request_id=request.request_id,
                source_id="ohlc-feed",
                source_revision=1,
                adapter_id="fixture-adapter",
                adapter_version="1",
                source_version="v1",
                rights_basis="LICENSED",
                received_at_utc="2026-12-05T09:59:50Z",
                complete=True,
                records=records,
            )
            ingested = store.ingest_provider_batch(
                batch, request=request, actor_ref="test",
                recorded_at_utc=as_of,
            )
            self.assertTrue(ingested.persisted)
            self.assertEqual(ingested.validation.disposition, "ACCEPTED")

            report = build_persisted_market_board(
                store,
                instruments=(("EURUSD", "FX", "SPOT"),),
                as_of_utc=as_of,
                ohlc_freshness=FreshnessPolicy("ohlc_candles", 3600),
                news_freshness=FreshnessPolicy("news_event", 86400),
            )
            self.assertEqual(report.requested_symbol_count, 1)
            self.assertEqual(report.analyzed_symbol_count, 1)
            self.assertEqual(report.blocked_symbol_count, 0)
            self.assertEqual(report.briefs[0].timeframe, "M5")
            self.assertEqual(report.briefs[0].news_status, "NO_MATCHING_NEWS")
            self.assertFalse(report.execution_allowed)
            self.assertTrue(report.human_review_required)
            self.assertTrue(store.verify())
