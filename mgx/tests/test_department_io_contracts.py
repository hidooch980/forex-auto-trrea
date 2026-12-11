import unittest
from dataclasses import replace

from mgx.department_io_contracts import (
    CONTRACTS,
    CONTRACT_VERSION,
    DepartmentIOContract,
    get_department_io_contract,
    validate_department_io_contracts,
)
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

    def test_d12_remains_independent_and_non_executing(self):
        contract = get_department_io_contract("D12")
        self.assertIn("VETO", contract.failure_dispositions)
        self.assertIn("no live-order authorization", contract.authority_boundary)


if __name__ == "__main__":
    unittest.main()
