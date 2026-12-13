import unittest
from mgx.departments import DEPARTMENTS, DepartmentStatus, department_readiness, validate_department_registry

class DepartmentRegistryTests(unittest.TestCase):
    def test_twelve_unique_departments(self):
        self.assertEqual(len(DEPARTMENTS), 12)
        self.assertEqual(len({d.department_id for d in DEPARTMENTS}), 12)
    def test_contracts_complete(self): self.assertEqual(validate_department_registry(), ())
    def test_separation_roles(self):
        for d in DEPARTMENTS:
            self.assertGreaterEqual(len(d.required_roles), 4)
            self.assertIn("independent_critic", d.required_roles)
    def test_dependency_graph_is_acyclic(self):
        from dataclasses import replace
        departments = list(DEPARTMENTS)
        d04 = next(i for i, d in enumerate(departments) if d.department_id == "D04")
        d09 = next(i for i, d in enumerate(departments) if d.department_id == "D09")
        departments[d04] = replace(departments[d04], dependencies=("D09",))
        departments[d09] = replace(departments[d09], dependencies=("D04", "D12"))
        self.assertTrue(any(error.startswith("dependency_cycle:") for error in validate_department_registry(tuple(departments))))

    def test_broker_identity_gate_precedes_execution_research_without_cycle(self):
        d09 = next(d for d in DEPARTMENTS if d.department_id == "D09")
        d04 = next(d for d in DEPARTMENTS if d.department_id == "D04")
        self.assertEqual(d09.dependencies, ("D12",))
        self.assertIn("D09", d04.dependencies)
        self.assertEqual(validate_department_registry(), ())

    def test_unknown_department_blocked(self):
        self.assertEqual(department_readiness("D99", dependencies_clear=True, evidence_complete=True, gates_passed=True), DepartmentStatus.BLOCKED)
    def test_blocked_dependency_blocks(self):
        self.assertEqual(department_readiness("D01", dependencies_clear=False, evidence_complete=True, gates_passed=True), DepartmentStatus.BLOCKED)
    def test_missing_evidence_not_ready(self):
        self.assertEqual(department_readiness("D01", dependencies_clear=True, evidence_complete=False, gates_passed=True), DepartmentStatus.INSUFFICIENT_EVIDENCE)
    def test_pass_is_review_only(self):
        self.assertEqual(department_readiness("D01", dependencies_clear=True, evidence_complete=True, gates_passed=True), DepartmentStatus.READY_FOR_REVIEW)

if __name__ == "__main__": unittest.main()