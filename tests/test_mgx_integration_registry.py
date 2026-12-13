from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "mgx" / "integration_registry.py"
SPEC = importlib.util.spec_from_file_location("mgx_integration_registry", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class IntegrationRegistryTests(unittest.TestCase):
    def test_all_evidence_references_resolve_to_source_symbols(self):
        self.assertEqual(MODULE.validate_integration_registry(), ())

    def test_registry_keeps_unimplemented_boundaries_explicit(self):
        gap_ids = {gap.gap_id for gap in MODULE.INTEGRATION_GAPS}
        self.assertIn("licensed_live_provider", gap_ids)
        self.assertIn("persistent_scheduler", gap_ids)
        self.assertIn("full_research_to_ea_runtime", gap_ids)
        self.assertTrue(all(gap.status not in {"IMPLEMENTED", "READY"} for gap in MODULE.INTEGRATION_GAPS))

    def test_registry_binds_edges_to_exact_existing_test_cases(self):
        self.assertTrue(all(edge.test_cases for edge in MODULE.INTEGRATION_EDGES))
        for edge in MODULE.INTEGRATION_EDGES:
            self.assertTrue(edge.test_paths)
            self.assertTrue(set(path for path, _ in edge.test_cases).issubset(set(edge.test_paths)))

    def test_edges_are_unique_and_execution_is_not_a_registry_status(self):
        ids = [edge.edge_id for edge in MODULE.INTEGRATION_EDGES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all("EXECUTION_AUTHORIZED" not in edge.status for edge in MODULE.INTEGRATION_EDGES))


if __name__ == "__main__":
    unittest.main()
