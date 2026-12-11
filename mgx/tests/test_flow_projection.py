import unittest
from mgx.financial_intelligence_architecture import ENGINE_CONTRACTS
from mgx.visual_contracts import FlowNodeStatus
from mgx.flow_projection import build_engine_dependency_graph

class FlowProjectionTests(unittest.TestCase):
    def test_graph_uses_all_registry_engines_and_unknown_runtime_status(self):
        graph=build_engine_dependency_graph(as_of_utc="2026-12-11T00:00:00Z")
        self.assertEqual({n.node_id for n in graph.nodes},{x.engine_id for x in ENGINE_CONTRACTS})
        self.assertTrue(all(n.status is FlowNodeStatus.UNKNOWN for n in graph.nodes))
        self.assertTrue(all(n.gate_reason=="STATIC_REGISTRY_ONLY_RUNTIME_STATUS_UNKNOWN" for n in graph.nodes))

    def test_dependencies_are_exact_declared_output_input_matches(self):
        graph=build_engine_dependency_graph(as_of_utc="2026-12-11T00:00:00Z")
        by_id={x.engine_id:x for x in ENGINE_CONTRACTS}
        for edge in graph.edges:
            self.assertIn(edge.condition.removeprefix("shared_contract:"),by_id[edge.source_node_id].outputs)
            self.assertIn(edge.condition.removeprefix("shared_contract:"),by_id[edge.target_node_id].required_inputs)

    def test_graph_is_deterministic(self):
        first=build_engine_dependency_graph(as_of_utc="2026-12-11T00:00:00Z")
        second=build_engine_dependency_graph(as_of_utc="2026-12-11T00:00:00Z")
        self.assertEqual(first,second)

if __name__=="__main__":
    unittest.main()
