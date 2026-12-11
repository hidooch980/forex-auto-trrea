import unittest
from dataclasses import replace

from mgx.department_io_contracts import (
    CONTRACTS,
    CONTRACT_VERSION,
    DepartmentIOContract,
    get_department_io_contract,
    validate_department_io_contracts,
    validate_evidence_packet_envelope,
)
from mgx.think_tank import EvidencePacket, Stance
from mgx.departments import DEPARTMENTS


class DepartmentIOContractTests(unittest.TestCase):
    def test_all_twelve_departments_have_one_contract(self):
        self.assertEqual(len(CONTRACTS), 12)
        self.assertEqual(len({contract.department_id for contract in CONTRACTS}), 12)
        self.assertEqual(validate_department_io_contracts(), ())

    def test_contract_inputs_and_outputs_match_department_registry(self):
        for department in DEPARTMENTS:
            contract = get_department_io_contract(department.department_id)
            self.assertIsNotNone(contract)
            self.assertEqual({name for name, _ in contract.input_fields}, set(department.inputs))
            self.assertEqual({name for name, _ in contract.output_fields}, set(department.outputs))

    def test_contract_version_is_explicit(self):
        self.assertTrue(all(contract.version == CONTRACT_VERSION for contract in CONTRACTS))

    def test_missing_department_contract_is_detected(self):
        self.assertIn("department_contract_coverage_mismatch", validate_department_io_contracts(CONTRACTS[:-1]))

    def test_unknown_field_type_is_rejected(self):
        original = CONTRACTS[0]
        invalid = replace(original, input_fields=((original.input_fields[0][0], "magic"),) + original.input_fields[1:])
        self.assertIn("D01:unknown_field_type", validate_department_io_contracts((invalid,) + CONTRACTS[1:]))

    def test_registry_input_drift_is_detected(self):
        departments = list(DEPARTMENTS)
        departments[0] = replace(departments[0], inputs=("changed_input",))
        self.assertIn("D01:input_contract_registry_mismatch", validate_department_io_contracts(departments=tuple(departments)))

    def test_evidence_envelope_required_for_every_department(self):
        invalid = replace(CONTRACTS[0], evidence_envelope=("source_id",))
        self.assertIn("D01:incomplete_evidence_envelope", validate_department_io_contracts((invalid,) + CONTRACTS[1:]))

    def test_valid_packet_satisfies_common_envelope(self):
        packet = EvidencePacket(
            packet_id="p1", department_id="D03", specialist_role_id="T13",
            stance=Stance.NO_VIEW, evidence_ids=("e1",), source_ids=("s1",),
            dataset_id="ds1", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="PASS",
        )
        self.assertEqual(validate_evidence_packet_envelope(packet, expected_department_id="D03"), ())

    def test_packet_missing_source_is_rejected_before_core_acceptance(self):
        packet = EvidencePacket(
            packet_id="p1", department_id="D03", specialist_role_id="T13",
            stance=Stance.NO_VIEW, evidence_ids=("e1",), source_ids=(),
            dataset_id="ds1", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="PASS",
        )
        self.assertIn("evidence_packet_source_ids_invalid",
                      validate_evidence_packet_envelope(packet, expected_department_id="D03"))

    def test_packet_wrong_department_is_rejected(self):
        packet = EvidencePacket(
            packet_id="p1", department_id="D07", specialist_role_id="T07",
            stance=Stance.NO_VIEW, evidence_ids=("e1",), source_ids=("s1",),
            dataset_id="ds1", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="PASS",
        )
        self.assertIn("evidence_packet_department_mismatch",
                      validate_evidence_packet_envelope(packet, expected_department_id="D03"))

    def test_explicit_independent_veto_survives_failed_quality_envelope(self):
        packet = EvidencePacket(
            packet_id="risk-veto", department_id="D10", specialist_role_id="T15",
            stance=Stance.NO_VIEW, evidence_ids=("e-risk",), source_ids=("s-risk",),
            dataset_id="risk-ds", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="FAIL", independent_veto=True,
        )
        self.assertEqual(validate_evidence_packet_envelope(packet, expected_department_id="D10"), ())

    def test_non_risk_department_cannot_assert_independent_veto(self):
        packet = EvidencePacket(
            packet_id="forged-veto", department_id="D03", specialist_role_id="T13",
            stance=Stance.NO_VIEW, evidence_ids=("e-risk",), source_ids=("s-risk",),
            dataset_id="ds", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="PASS", independent_veto=True,
        )
        self.assertIn("evidence_packet_governance_flag_unauthorized_department",
                      validate_evidence_packet_envelope(packet, expected_department_id="D03"))

    def test_non_d10_failed_quality_cannot_masquerade_as_risk_veto(self):
        packet = EvidencePacket(
            packet_id="forged-failure", department_id="D03", specialist_role_id="T13",
            stance=Stance.NO_VIEW, evidence_ids=("e-risk",), source_ids=("s-risk",),
            dataset_id="ds", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="FAIL", independent_veto=True,
        )
        errors = validate_evidence_packet_envelope(packet, expected_department_id="D03")
        self.assertIn("evidence_packet_governance_flag_unauthorized_department", errors)
        self.assertIn("evidence_packet_quality_not_pass", errors)

    def test_failed_quality_without_veto_remains_rejected(self):
        packet = EvidencePacket(
            packet_id="risk-fail", department_id="D10", specialist_role_id="T15",
            stance=Stance.NO_VIEW, evidence_ids=("e-risk",), source_ids=("s-risk",),
            dataset_id="risk-ds", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="FAIL",
        )
        self.assertIn("evidence_packet_quality_not_pass",
                      validate_evidence_packet_envelope(packet, expected_department_id="D10"))

    def test_packet_quality_failure_is_not_accepted_as_valid_envelope(self):
        packet = EvidencePacket(
            packet_id="p1", department_id="D03", specialist_role_id="T13",
            stance=Stance.NO_VIEW, evidence_ids=("e1",), source_ids=("s1",),
            dataset_id="ds1", as_of_utc="2026-12-11T12:00:00Z",
            quality_status="STALE",
        )
        self.assertIn("evidence_packet_quality_not_pass",
                      validate_evidence_packet_envelope(packet, expected_department_id="D03"))

    def test_d12_remains_independent_and_non_executing(self):
        contract = get_department_io_contract("D12")
        self.assertIn("VETO", contract.failure_dispositions)
        self.assertIn("no live-order authorization", contract.authority_boundary)


if __name__ == "__main__":
    unittest.main()
