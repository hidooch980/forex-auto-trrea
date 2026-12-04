import unittest
from mgx.memory_graph import MemoryEdge, MemoryKind, MemoryNode, trace_ancestors, validate_memory_graph

def node(nid, kind=MemoryKind.EVIDENCE, sources=()):
    return MemoryNode(nid, kind, "EURUSD", "2026-12-04T12:00:00Z", "sha256:"+nid, sources, "UNASSESSED")

class MemoryGraphTests(unittest.TestCase):
    def test_valid_provenance_graph(self):
        nodes=(node("s",MemoryKind.SOURCE),node("e",MemoryKind.EVIDENCE,("s",)),node("c",MemoryKind.CLAIM,("s",)))
        edges=(MemoryEdge("c","SUPPORTED_BY","e"),MemoryEdge("e","DERIVED_FROM","s"))
        self.assertTrue(validate_memory_graph(nodes,edges).valid)
    def test_claim_without_source_fails(self):
        self.assertFalse(validate_memory_graph((node("c",MemoryKind.CLAIM),),()).valid)
    def test_dangling_edge_fails(self):
        report=validate_memory_graph((node("a"),),(MemoryEdge("a","SUPPORTED_BY","missing"),))
        self.assertIn("dangling_edge:a:missing",report.errors)
    def test_correction_relation_requires_correction_node(self):
        report=validate_memory_graph((node("a"),node("b")),(MemoryEdge("a","CORRECTS","b"),))
        self.assertIn("correction_edge_must_start_at_correction_node",report.errors)
    def test_ancestor_trace_is_cycle_safe_and_sorted(self):
        edges=(MemoryEdge("a","DERIVED_FROM","b"),MemoryEdge("b","DERIVED_FROM","c"),MemoryEdge("c","DERIVED_FROM","a"))
        self.assertEqual(trace_ancestors("a",edges),("a","b","c"))

if __name__=="__main__": unittest.main()
