import unittest

from mgx.execution_capability_adapters import (
    BrokerFeeSchedule, ExecutionResearchContext, build_execution_capabilities,
)
from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.think_tank import DossierStatus

ASOF = "2026-12-11T00:00:00Z"
HEADER = ("broker_id,dataset_id,timestamp_utc,symbol,account_type,session,event_window,"
          "side,bid,ask,point_size,requested_price,fill_price,fill_status,latency_ms\n")

def csv_rows(*, age_timestamp="2026-12-10T23:00:00Z", samples=30):
    lines = []
    for broker in ("broker-a", "broker-b"):
        for _ in range(samples):
            lines.append(
                f"{broker},exec-dataset,{age_timestamp},EURUSD,raw,London,normal,"
                "buy,1.1000,1.1001,0.0001,1.1001,1.1002,filled,100\n"
            )
    return HEADER + "".join(lines)

def fees():
    return (
        BrokerFeeSchedule("broker-a", "fees-source-a", "fees-a", ASOF, "USD", 7.0, -3.0, 1.0),
        BrokerFeeSchedule("broker-b", "fees-source-b", "fees-b", ASOF, "USD", 5.0, -2.0, 0.5),
    )

def context(**overrides):
    values = dict(
        csv_content=csv_rows(), source_id="operator-mt5-export",
        dataset_id="exec-dataset", fee_schedules=fees(), lot_size=1.0,
        holding_days=2.0, max_age_seconds=86400, minimum_samples_per_broker=30,
    )
    values.update(overrides)
    return ExecutionResearchContext(**values)

def request(execution_context=None):
    return ResearchRequest(
        request_id="d04-test", instrument_id="EURUSD", hall_id="H01",
        as_of_utc=ASOF, required_departments=("D04",),
        minimum_evidence_packets=1, execution_context=execution_context,
    )

class ExecutionCapabilityAdapterTests(unittest.TestCase):
    def core(self):
        return MGXCore(build_execution_capabilities())

    def test_execution_cost_analysis_enters_single_core(self):
        result = self.core().run_research(request(context()))
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)
        self.assertIn("D04", result.dossier.departments_covered)
        lineage = result.dossier.packet_lineage[0]
        self.assertIn("operator-mt5-export", lineage.source_ids)
        self.assertIn("fee-schedule:fees-a", lineage.evidence_ids)

    def test_missing_context_fails_closed(self):
        result = self.core().run_research(request())
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_stale_execution_observations_fail_closed(self):
        result = self.core().run_research(request(context(
            csv_content=csv_rows(age_timestamp="2026-12-01T00:00:00Z")
        )))
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_missing_fee_schedule_for_broker_fails_closed(self):
        result = self.core().run_research(request(context(fee_schedules=fees()[:1])))
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_insufficient_cross_broker_samples_fail_closed(self):
        result = self.core().run_research(request(context(
            csv_content=csv_rows(samples=2)
        )))
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_invalid_fee_scenario_fails_closed(self):
        result = self.core().run_research(request(context(lot_size=float("nan"))))
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_instrument_mismatch_fails_closed(self):
        result = self.core().run_research(request(context(
            csv_content=csv_rows().replace("EURUSD", "GBPUSD")
        )))
        self.assertEqual(result.failed_capabilities, ("broker_execution_cost_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_fee_currency_and_scenario_are_explicit_not_ranking(self):
        packet = build_execution_capabilities()[0].run(request(context()))
        self.assertEqual(packet.stance.value, "NO_VIEW")
        self.assertIn(
            "commission_and_swap_are_declared_scenario_estimates_not_observed_account_charges",
            packet.limitations,
        )
        self.assertIn("no_composite_broker_ranking_or_endorsement", packet.limitations)
        self.assertIn("execution_authority_not_granted", packet.limitations)
        report = next(item for item in packet.limitations
                      if item.startswith("execution_report_json:"))
        self.assertIn('"scenario_total_long":1.0', report)
        self.assertIn('"spread_median_points":1.0', report)

if __name__ == "__main__":
    unittest.main()
