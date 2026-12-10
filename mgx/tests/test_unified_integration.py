from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mgx.mieds import MarketFeedContract, MarketKind
from mgx.omnibrain_runtime import OmniBrainCoordinator
from mgx.phase3_runtime import Phase3Journal
from mgx.unified_integration import (
    UnifiedIntegrationError,
    plan_fx_research_from_mt5,
)


class UnifiedIntegrationTests(unittest.TestCase):
    def _journal(self, path: Path) -> Phase3Journal:
        journal = Phase3Journal.create_new(path)
        journal.append(
            event_id="quote-1", event_type="market_data_quote",
            subject_id="Demo-Server:EURUSD", actor_ref="mt5-collector",
            recorded_at_utc="2026-12-10T10:00:01Z",
            idempotency_key="quote-1",
            payload={
                "quality": "VALID", "broker_server": "Demo-Server",
                "symbol": "EURUSD", "source": "MT5_TERMINAL",
                "source_time_utc": "2026-12-10T10:00:00Z",
                "received_utc": "2026-12-10T10:00:01Z",
                "bid": 1.1, "ask": 1.1002,
            },
        )
        return journal

    def test_validated_mieds_quote_enters_omnibrain_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            result = plan_fx_research_from_mt5(
                coordinator, journal, run_id="fx-run-1",
                actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:02Z",
                as_of_utc="2026-12-10T10:00:02Z",
                venue="Demo-Server", timeframe="M15",
                feed_contracts={
                    "Demo-Server:EURUSD": MarketFeedContract(
                        "FX:EURUSD", MarketKind.SPOT_FX, "EURUSD-SPOT",
                        "mt5-csv-v1", "owner-approved-local-terminal",
                    )
                },
                max_age_seconds=5,
            )
            self.assertEqual(result["plan"]["subject_id"], "FX:EURUSD")
            self.assertEqual(result["integration"]["path"],
                             ["PHASE3_JOURNAL", "MIEDS", "OMNIBRAIN"])
            self.assertEqual(result["integration"]["validated_quote_count"], 1)
            self.assertFalse(result["integration"]["agents_invoked"])
            registry = result["integration"]["engine_registry"]
            self.assertEqual(registry["engine_count"], 16)
            self.assertEqual(len(registry["engines"]), 16)
            self.assertFalse(registry["engines_invoked"])
            self.assertEqual(registry["state_counts"]["IMPLEMENTED"], 0)
            self.assertEqual(registry["state_counts"]["PARTIAL"], 15)
            self.assertEqual(registry["state_counts"]["POLICY_ONLY"], 1)
            self.assertFalse(result["plan"]["execution_allowed"])
            self.assertIn("source_count_below_two", result["plan"]["quality_flags"])

    def test_empty_or_unmapped_feed_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            with self.assertRaisesRegex(UnifiedIntegrationError,
                                        "no_validated_quotes_available"):
                plan_fx_research_from_mt5(
                    coordinator, journal, run_id="fx-run-empty",
                    actor_ref="test-owner",
                    recorded_at_utc="2026-12-10T10:00:02Z",
                    as_of_utc="2026-12-10T10:00:02Z",
                    venue="Demo-Server", timeframe="M15",
                    feed_contracts={
                        "Demo-Server:GBPUSD": MarketFeedContract(
                            "FX:GBPUSD", MarketKind.SPOT_FX, "GBPUSD-SPOT",
                            "mt5-csv-v1", "owner-approved-local-terminal",
                        )
                    },
                    max_age_seconds=5,
                )

    def test_mixed_instrument_feed_cannot_become_one_research_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            journal.append(
                event_id="quote-2", event_type="market_data_quote",
                subject_id="Demo-Server:GBPUSD", actor_ref="mt5-collector",
                recorded_at_utc="2026-12-10T10:00:01Z",
                idempotency_key="quote-2",
                payload={
                    "quality": "VALID", "broker_server": "Demo-Server",
                    "symbol": "GBPUSD", "source": "MT5_TERMINAL",
                    "source_time_utc": "2026-12-10T10:00:00Z",
                    "received_utc": "2026-12-10T10:00:01Z",
                    "bid": 1.27, "ask": 1.2702,
                },
            )
            coordinator = OmniBrainCoordinator(journal)
            contracts = {
                f"Demo-Server:{symbol}": MarketFeedContract(
                    f"FX:{symbol}", MarketKind.SPOT_FX, f"{symbol}-SPOT",
                    "mt5-csv-v1", "owner-approved-local-terminal",
                )
                for symbol in ("EURUSD", "GBPUSD")
            }
            with self.assertRaisesRegex(UnifiedIntegrationError,
                                        "one_instrument_per_research_run_required"):
                plan_fx_research_from_mt5(
                    coordinator, journal, run_id="fx-run-mixed",
                    actor_ref="test-owner",
                    recorded_at_utc="2026-12-10T10:00:02Z",
                    as_of_utc="2026-12-10T10:00:02Z",
                    venue="Demo-Server", timeframe="M15",
                    feed_contracts=contracts, max_age_seconds=5,
                )


if __name__ == "__main__":
    unittest.main()
