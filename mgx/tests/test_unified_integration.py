from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mgx.mieds import MarketFeedContract, MarketKind
from mgx.omnibrain_runtime import OmniBrainCoordinator, OmniBrainValidationError
from mgx.financial_intelligence_architecture import ResearchPacket
from mgx.integration_registry import INTEGRATION_EDGES, validate_integration_registry
from mgx.phase3_runtime import Phase3Journal
from mgx.unified_integration import (
    UnifiedIntegrationError,
    plan_fx_research_from_mt5,
    plan_fx_candle_research_from_store,
    finalize_mgx_research_decision,
)


@dataclass(frozen=True)
class _FixtureHypothesis:
    hypothesis_id: str
    direction: str
    instrument_id: str
    timeframe: str


@dataclass(frozen=True)
class _FixtureStructuralHypothesis:
    hypothesis_id: str
    instrument_id: str
    asset_class: str
    market_scope: str
    timeframe: str
    side_bias: str
    status: str
    as_of_utc: str
    displacement_time_utc: str
    origin_time_utc: str
    zone_low: float
    zone_high: float
    supporting_source_ids: tuple[str, ...]
    supporting_evidence_ids: tuple[str, ...]
    counter_structure_refs: tuple[str, ...]
    structure_ref: str
    explanation: str
    score: None = None
    entry_map: None = None
    is_trade_signal: bool = False
    human_review_required: bool = True
    execution_allowed: bool = False


def _technical_intake(*, disposition="READY_FOR_ANALYST_ASSEMBLY"):
    record = SimpleNamespace(source_id="mt5-reviewed", rights_basis="owner-approved-local-export")
    snapshot = SimpleNamespace(
        records=(record,), record_ids=("mt5ohlc:record-1",),
        disposition=disposition, as_of_utc="2026-12-10T10:00:00Z",
        fusion=SimpleNamespace(status="VALID", evidence_hash="a" * 64),
    )
    generation = SimpleNamespace(
        timeframe="M15", confirmed_pivot_count=4,
        status=("HYPOTHESES_FOR_HUMAN_REVIEW" if disposition == "READY_FOR_ANALYST_ASSEMBLY" else "BLOCKED"),
        hypotheses=(_FixtureHypothesis("hyp-1", "BUY", "EURUSD", "M15"),)
                    if disposition == "READY_FOR_ANALYST_ASSEMBLY" else (),
    )
    structural = (
        SimpleNamespace(
            hypotheses=(_FixtureStructuralHypothesis(
                hypothesis_id="ob-hyp-1", instrument_id="EURUSD",
                asset_class="FX", market_scope="Demo-Server/terminal-01",
                timeframe="M15", side_bias="BUY", status="RESEARCH_CANDIDATE",
                as_of_utc="2026-12-10T10:00:00Z",
                displacement_time_utc="2026-12-10T09:45:00Z",
                origin_time_utc="2026-12-10T09:30:00Z",
                zone_low=1.099, zone_high=1.100,
                supporting_source_ids=("mt5-reviewed",),
                supporting_evidence_ids=("mt5ohlc:record-1",),
                counter_structure_refs=(), structure_ref="b" * 64,
                explanation="Confirmed swing break; research only.",
            ),),
            rejected_structure_count=0,
            limitations=("fixture structure only",),
            execution_allowed=False, human_review_required=True,
        )
        if disposition == "READY_FOR_ANALYST_ASSEMBLY" else None
    )
    return SimpleNamespace(snapshot=snapshot, generation=generation,
                           structural_generation=structural)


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
            events = journal.list_events(after_sequence=0, limit=100)
            desk_outputs = [
                event for event in events
                if event.event_type == "omnibrain_desk_output"
                and event.payload.get("run_id") == "fx-run-1"
            ]
            self.assertEqual(len(desk_outputs), 1)
            self.assertEqual(desk_outputs[0].payload["desk_id"], "C03")
            self.assertEqual(
                desk_outputs[0].payload["result"]["observation_type"],
                "validated_fx_quote_intake",
            )
            self.assertEqual(
                desk_outputs[0].payload["result"]["quotes"][0]["evidence_id"],
                result["plan"]["evidence_ids"][0],
            )
            self.assertIn("not a completed FX research dossier",
                          desk_outputs[0].payload["limitations"][0])
            desk_statuses = [
                event.payload["status"] for event in events
                if event.event_type == "omnibrain_task_status"
                and event.payload.get("run_id") == "fx-run-1"
                and event.payload.get("desk_id") == "C03"
            ]
            self.assertEqual(desk_statuses, ["IN_PROGRESS"])
            self.assertTrue(journal.verify())
            registry = result["integration"]["engine_registry"]
            self.assertEqual(registry["engine_count"], 16)
            self.assertEqual(len(registry["engines"]), 16)
            self.assertFalse(registry["engines_invoked"])
            self.assertEqual(registry["state_counts"]["IMPLEMENTED"], 0)
            self.assertEqual(registry["state_counts"]["PARTIAL"], 15)
            self.assertEqual(registry["state_counts"]["POLICY_ONLY"], 1)
            self.assertFalse(result["plan"]["execution_allowed"])
            self.assertIn("source_count_below_two", result["plan"]["quality_flags"])

    def test_persisted_candle_research_completes_c09_and_c10_with_run_bound_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Phase3Journal.create_new(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            with patch(
                "mgx.technical_research_pipeline.discover_persisted_structure_hypotheses",
                return_value=_technical_intake(),
            ):
                result = plan_fx_candle_research_from_store(
                    coordinator, object(), run_id="candle-run-1",
                    actor_ref="test-owner", recorded_at_utc="2026-12-10T10:00:02Z",
                    as_of_utc="2026-12-10T10:00:00Z", venue="Demo-Server",
                    symbol="EURUSD", market_scope="Demo-Server/terminal-01",
                    policies={"ohlc_candles": object()},
                )
            self.assertEqual(result["desk_status"], "COMPLETED")
            self.assertEqual(result["desk_statuses"], {"C09": "COMPLETED", "C10": "COMPLETED"})
            self.assertEqual(result["plan"]["evidence_ids"], ["mt5ohlc:record-1"])
            self.assertEqual(result["liquidity_smc_research"]["hypothesis_count"], 1)
            self.assertEqual(result["technical_research"]["hypothesis_status"],
                             "HYPOTHESES_FOR_HUMAN_REVIEW")
            events = journal.list_events(after_sequence=0, limit=100)
            output = next(e for e in events if e.event_type == "omnibrain_desk_output")
            self.assertEqual(output.payload["desk_id"], "C09")
            self.assertEqual(output.payload["evidence_ids"], ["mt5ohlc:record-1"])
            c10_output = next(
                e for e in events if e.event_type == "omnibrain_desk_output"
                and e.payload["desk_id"] == "C10"
            )
            self.assertEqual(c10_output.payload["evidence_ids"], ["mt5ohlc:record-1"])
            self.assertEqual(c10_output.payload["result"]["hypotheses"][0]["hypothesis_id"],
                             "ob-hyp-1")
            self.assertFalse(c10_output.payload["result"]["execution_allowed"])
            statuses = [
                e.payload["status"] for e in events
                if e.event_type == "omnibrain_task_status"
                and e.payload.get("desk_id") == "C09"
            ]
            self.assertEqual(statuses, ["IN_PROGRESS", "COMPLETED"])
            c10_statuses = [
                e.payload["status"] for e in events
                if e.event_type == "omnibrain_task_status"
                and e.payload.get("desk_id") == "C10"
            ]
            self.assertEqual(c10_statuses, ["IN_PROGRESS", "COMPLETED"])
            self.assertFalse(output.payload["execution_allowed"])
            self.assertTrue(journal.verify())

    def test_blocked_persisted_candle_snapshot_blocks_c09_and_c10_without_fake_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Phase3Journal.create_new(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            with patch(
                "mgx.technical_research_pipeline.discover_persisted_structure_hypotheses",
                return_value=_technical_intake(disposition="BLOCKED"),
            ):
                result = plan_fx_candle_research_from_store(
                    coordinator, object(), run_id="candle-run-blocked",
                    actor_ref="test-owner", recorded_at_utc="2026-12-10T10:00:02Z",
                    as_of_utc="2026-12-10T10:00:00Z", venue="Demo-Server",
                    symbol="EURUSD", market_scope="Demo-Server/terminal-01",
                    policies={"ohlc_candles": object()},
                )
            self.assertEqual(result["desk_status"], "BLOCKED")
            self.assertEqual(result["desk_statuses"], {"C09": "BLOCKED", "C10": "BLOCKED"})
            events = journal.list_events(after_sequence=0, limit=100)
            self.assertFalse(any(
                e.event_type == "omnibrain_desk_output"
                and e.payload.get("desk_id") == "C09" for e in events
            ))
            statuses = [
                e.payload["status"] for e in events
                if e.event_type == "omnibrain_task_status"
                and e.payload.get("desk_id") == "C09"
            ]
            self.assertEqual(statuses, ["IN_PROGRESS", "BLOCKED"])
            c10_statuses = [
                e.payload["status"] for e in events
                if e.event_type == "omnibrain_task_status"
                and e.payload.get("desk_id") == "C10"
            ]
            self.assertEqual(c10_statuses, ["IN_PROGRESS", "BLOCKED"])
            self.assertTrue(journal.verify())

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


    def _research_packet(self, plan, **changes):
        values = dict(
            packet_id="decision-packet-1",
            instrument_id=plan["subject_id"],
            timeframe=plan["timeframe"],
            as_of_utc=plan["as_of_utc"],
            source_ids=tuple(plan["source_ids"]),
            evidence_ids=tuple(plan["evidence_ids"]),
            dataset_hash=plan["dataset_hash"].removeprefix("sha256:"),
            data_quality="PASS",
            cost_model_complete=True,
            strategy_validation="PASS",
            risk_disposition="PASS",
            independent_risk_reviewer_id="independent-risk-reviewer",
            proposer_identity_id="research-proposer",
            prop_firm_account=False,
            prop_compliance_disposition="NOT_APPLICABLE",
            adversarial_review_complete=True,
            material_conflict=False,
            critical_audit_flags=(),
            strategy_validation_hash="a" * 64,
            pre_trade_council_hash="b" * 64,
        )
        values.update(changes)
        return ResearchPacket(**values)

    def _complete_all_desks(self, coordinator, plan, run_id):
        for desk in plan["desk_assignments"]:
            desk_id = desk["desk_id"]
            coordinator.record_desk_output(
                run_id=run_id, desk_id=desk_id, actor_ref="test-desk-fixture",
                recorded_at_utc="2026-12-10T10:00:03Z",
                output_id=f"{run_id}-{desk_id}",
                evidence_ids=plan["evidence_ids"],
                result={"fixture": "synthetic_test_only"},
                limitations=("synthetic test fixture; not a deployed agent result",),
            )
            existing_statuses = [
                event.payload["status"]
                for event in coordinator._all_events()
                if event.event_type == "omnibrain_task_status"
                and event.payload.get("run_id") == run_id
                and event.payload.get("desk_id") == desk_id
            ]
            if not existing_statuses or existing_statuses[-1] != "IN_PROGRESS":
                coordinator.update_desk_status(
                    run_id=run_id, desk_id=desk_id, status="IN_PROGRESS",
                    transition_id=f"{run_id}-{desk_id}-start",
                    actor_ref="test-desk-fixture",
                    recorded_at_utc="2026-12-10T10:00:03Z",
                    note="test fixture starts desk lifecycle",
                )
            coordinator.update_desk_status(
                run_id=run_id, desk_id=desk_id, status="COMPLETED",
                transition_id=f"{run_id}-{desk_id}-complete",
                actor_ref="test-desk-fixture",
                recorded_at_utc="2026-12-10T10:00:03Z",
                note="test fixture records output before completion",
            )

    def test_canonical_decision_is_persisted_but_not_execution_authorized(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-run-1",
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
            self._complete_all_desks(coordinator, planned["plan"], "decision-run-1")
            result = finalize_mgx_research_decision(
                coordinator, run_id="decision-run-1",
                decision_id="decision-1", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:03Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="BUY",
            )
            decision = result["decision"]
            self.assertEqual(decision["candidate_direction"], "BUY")
            self.assertEqual(decision["research_direction"], "BUY")
            self.assertEqual(decision["disposition"], "READY_FOR_HUMAN_REVIEW")
            self.assertTrue(decision["desk_coverage_complete"])
            self.assertEqual(decision["completed_desk_count"], decision["required_desk_count"])
            self.assertTrue(decision["human_approval_required"])
            self.assertFalse(decision["execution_allowed"])
            self.assertFalse(result["execution_allowed"])
            events = [e for e in journal.list_events(after_sequence=0, limit=100)
                      if e.event_type == "omnibrain_final_decision"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].payload["decision_hash"], decision["decision_hash"])

    def test_candidate_wait_and_no_trade_never_become_review_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-nonaction-run",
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
            self._complete_all_desks(coordinator, planned["plan"], "decision-nonaction-run")
            wait_result = finalize_mgx_research_decision(
                coordinator, run_id="decision-nonaction-run",
                decision_id="decision-candidate-wait", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:04Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="WAIT",
            )
            no_trade_result = finalize_mgx_research_decision(
                coordinator, run_id="decision-nonaction-run",
                decision_id="decision-candidate-no-trade", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:05Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="NO_TRADE",
            )
            self.assertEqual(wait_result["decision"]["disposition"], "WAIT")
            self.assertEqual(wait_result["decision"]["research_direction"], "WAIT")
            self.assertEqual(no_trade_result["decision"]["disposition"], "NO_TRADE")
            self.assertEqual(no_trade_result["decision"]["research_direction"], "NO_TRADE")
            self.assertFalse(wait_result["execution_allowed"])
            self.assertFalse(no_trade_result["execution_allowed"])

    def test_unbound_historical_desk_output_cannot_complete_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-unbound-evidence-run",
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
                requested_desk_ids=("C09",),
            )
            journal.append(
                event_id="legacy-unbound-output", event_type="omnibrain_desk_output",
                subject_id="decision-unbound-evidence-run", actor_ref="legacy-import",
                recorded_at_utc="2026-12-10T10:00:03Z",
                idempotency_key="legacy-unbound-output",
                payload={
                    "run_id": "decision-unbound-evidence-run", "desk_id": "C09",
                    "evidence_ids": ["evidence-from-another-run"],
                    "result": {"finding": "untrusted legacy record"},
                    "limitations": ["evidence lineage not bound"],
                    "execution_allowed": False,
                },
            )
            coordinator.update_desk_status(
                run_id="decision-unbound-evidence-run", desk_id="C09",
                status="IN_PROGRESS", transition_id="unbound-start",
                actor_ref="test-owner", recorded_at_utc="2026-12-10T10:00:03Z",
                note="legacy output is present but unbound",
            )
            with self.assertRaisesRegex(
                OmniBrainValidationError,
                "desk_output_with_run_bound_evidence_required_before_completion",
            ):
                coordinator.update_desk_status(
                    run_id="decision-unbound-evidence-run", desk_id="C09",
                    status="COMPLETED", transition_id="unbound-complete",
                    actor_ref="test-owner", recorded_at_utc="2026-12-10T10:00:04Z",
                    note="unbound evidence must not complete a desk",
                )
            result = finalize_mgx_research_decision(
                coordinator, run_id="decision-unbound-evidence-run",
                decision_id="decision-unbound-evidence", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:05Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="BUY",
            )
            decision = result["decision"]
            self.assertIn("C09", decision["missing_desk_ids"])
            self.assertNotIn("C09", decision["completed_desk_ids"])
            self.assertEqual(decision["disposition"], "WAIT")
            self.assertFalse(result["execution_allowed"])
            self.assertTrue(journal.verify())

    def test_chart_desk_stays_pending_without_ohlc_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="chart-without-ohlc-run",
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
                requested_desk_ids=("C09",),
            )
            events = journal.list_events(after_sequence=0, limit=100)
            chart_outputs = [
                event for event in events
                if event.event_type == "omnibrain_desk_output"
                and event.payload.get("run_id") == "chart-without-ohlc-run"
                and event.payload.get("desk_id") == "C09"
            ]
            self.assertEqual(chart_outputs, [])
            chart_statuses = [
                event.payload["status"] for event in events
                if event.event_type == "omnibrain_task_status"
                and event.payload.get("run_id") == "chart-without-ohlc-run"
                and event.payload.get("desk_id") == "C09"
            ]
            self.assertEqual(chart_statuses, [])
            decision = finalize_mgx_research_decision(
                coordinator, run_id="chart-without-ohlc-run",
                decision_id="chart-without-ohlc-decision", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:03Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="BUY",
            )["decision"]
            self.assertEqual(decision["disposition"], "WAIT")
            self.assertIn("C09", decision["missing_desk_ids"])
            self.assertFalse(decision["desk_coverage_complete"])
            self.assertTrue(journal.verify())

    def test_missing_desk_outputs_force_wait_even_with_valid_gate_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-incomplete-run",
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
            result = finalize_mgx_research_decision(
                coordinator, run_id="decision-incomplete-run",
                decision_id="decision-incomplete", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:03Z",
                packet=self._research_packet(planned["plan"]),
                candidate_direction="BUY",
            )
            self.assertEqual(result["decision"]["disposition"], "WAIT")
            self.assertEqual(result["decision"]["research_direction"], "WAIT")
            self.assertFalse(result["decision"]["desk_coverage_complete"])
            self.assertGreater(result["decision"]["required_desk_count"], 0)
            self.assertFalse(result["execution_allowed"])

    def test_risk_or_prop_veto_forces_no_trade(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-veto-run",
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
            risk_result = finalize_mgx_research_decision(
                coordinator, run_id="decision-veto-run",
                decision_id="decision-risk-veto", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:03Z",
                packet=self._research_packet(planned["plan"], risk_disposition="VETO"),
                candidate_direction="BUY",
            )
            prop_result = finalize_mgx_research_decision(
                coordinator, run_id="decision-veto-run",
                decision_id="decision-prop-veto", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:04Z",
                packet=self._research_packet(
                    planned["plan"], prop_firm_account=True,
                    prop_compliance_disposition="UNKNOWN",
                ),
                candidate_direction="SELL",
            )
            self.assertEqual(risk_result["decision"]["disposition"], "NO_TRADE")
            self.assertEqual(risk_result["decision"]["research_direction"], "NO_TRADE")
            self.assertEqual(prop_result["decision"]["disposition"], "NO_TRADE")
            self.assertEqual(prop_result["decision"]["research_direction"], "NO_TRADE")
            self.assertFalse(risk_result["execution_allowed"])
            self.assertFalse(prop_result["execution_allowed"])

    def test_decision_cannot_switch_instrument_or_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = self._journal(Path(tmp) / "phase3.sqlite")
            coordinator = OmniBrainCoordinator(journal)
            planned = plan_fx_research_from_mt5(
                coordinator, journal, run_id="decision-lineage-run",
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
            packet = self._research_packet(
                planned["plan"], dataset_hash="c" * 64,
            )
            with self.assertRaisesRegex(UnifiedIntegrationError,
                                        "decision_dataset_hash_mismatch"):
                finalize_mgx_research_decision(
                    coordinator, run_id="decision-lineage-run",
                    decision_id="decision-bad-lineage", actor_ref="test-owner",
                    recorded_at_utc="2026-12-10T10:00:03Z",
                    packet=packet, candidate_direction="BUY",
                )


    def test_unified_research_and_decision_are_in_canonical_integration_registry(self):
        edge_ids = {edge.edge_id for edge in INTEGRATION_EDGES}
        self.assertIn("phase3_mieds_to_omnibrain_unified_research", edge_ids)
        self.assertIn("omnibrain_gated_decision_to_phase3_journal", edge_ids)
        self.assertIn("technical_hypothesis_to_omnibrain_c09_c10", edge_ids)
        self.assertEqual(len(INTEGRATION_EDGES), 13)
        self.assertEqual(validate_integration_registry(), ())



if __name__ == "__main__":
    unittest.main()
