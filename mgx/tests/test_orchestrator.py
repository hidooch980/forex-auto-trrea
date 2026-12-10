import unittest

from mgx.orchestrator import (
    CapabilityBinding, CanonicalState, MGXCore, MGXCoreError, ResearchRequest,
)
from mgx.think_tank import EvidencePacket, Stance, DossierStatus
from mgx.governance_control_plane import WorkflowStatus

ASOF = "2026-12-10T12:00:00Z"


def packet(pid, department, **kwargs):
    values = dict(
        packet_id=pid, department_id=department, specialist_role_id="T01",
        stance=Stance.NEUTRAL, evidence_ids=(f"e-{pid}",),
        source_ids=(f"s-{pid}",), dataset_id="dataset-1",
        as_of_utc=ASOF, quality_status="PASS",
    )
    values.update(kwargs)
    return EvidencePacket(**values)


def request(**kwargs):
    values = dict(
        request_id="req-1", instrument_id="EURUSD", hall_id="H01",
        as_of_utc=ASOF, required_departments=("D01", "D02", "D03"),
        minimum_evidence_packets=3,
    )
    values.update(kwargs)
    return ResearchRequest(**values)


class MGXCoreTests(unittest.TestCase):
    def core(self):
        return MGXCore((
            CapabilityBinding("technical", "D01", lambda req: packet("p1", "D01")),
            CapabilityBinding("macro", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("data", "D03", lambda req: packet("p3", "D03")),
        ))

    def test_one_core_invokes_registered_capabilities_and_returns_no_command(self):
        result = self.core().run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.workflow.status, WorkflowStatus.BLOCKED)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_capability_failure_fails_closed(self):
        core = self.core()
        core.register(CapabilityBinding("broken", "D04", lambda req: (_ for _ in ()).throw(RuntimeError())))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("broken",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)

    def test_veto_has_priority_and_no_trade(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", independent_veto=True)),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertEqual(result.workflow.status, WorkflowStatus.VETOED)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_conflicting_research_is_no_trade(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", stance=Stance.BULLISH)),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02", stance=Stance.BEARISH)),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.CONFLICTED_NO_TRADE)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_wrong_department_output_is_rejected(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D99")),
        ))
        result = core.run_research(request(minimum_evidence_packets=1))
        self.assertEqual(result.failed_capabilities, ("a",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


    def test_packet_timestamp_mismatch_fails_closed(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", as_of_utc="2026-12-09T12:00:00Z")),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("a",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_duplicate_packet_identity_fails_closed(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("duplicate", "D01")),
            CapabilityBinding("b", "D02", lambda req: packet("duplicate", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("b",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_duplicate_capability_id_rejected(self):
        core = MGXCore((CapabilityBinding("a", "D01", lambda req: packet("p1", "D01")),))
        with self.assertRaisesRegex(MGXCoreError, "duplicate_capability_id"):
            core.register(CapabilityBinding("a", "D02", lambda req: packet("p2", "D02")))

    def test_empty_registry_does_not_create_decision(self):
        result = MGXCore().run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


if __name__ == "__main__":
    unittest.main()
