from __future__ import annotations

import unittest

from mgx.integration_registry import (
    INTEGRATION_EDGES,
    INTEGRATION_GAPS,
    validate_integration_registry,
)


class IntegrationRegistryTests(unittest.TestCase):
    def test_all_evidence_references_resolve_to_source_symbols(self):
        self.assertEqual(validate_integration_registry(), ())

    def test_registry_keeps_unimplemented_boundaries_explicit(self):
        gap_ids = {gap.gap_id for gap in INTEGRATION_GAPS}
        self.assertIn("licensed_live_provider", gap_ids)
        self.assertIn("persistent_scheduler", gap_ids)
        self.assertIn("full_research_to_ea_runtime", gap_ids)
        self.assertTrue(all(gap.status not in {"IMPLEMENTED", "READY"} for gap in INTEGRATION_GAPS))

    def test_edges_are_unique_and_execution_is_not_a_registry_status(self):
        ids = [edge.edge_id for edge in INTEGRATION_EDGES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all("EXECUTION_AUTHORIZED" not in edge.status for edge in INTEGRATION_EDGES))


if __name__ == "__main__":
    unittest.main()
