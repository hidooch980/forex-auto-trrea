import unittest
from dataclasses import replace
from mgx.visual_contracts import (ChartOverlay, ChartViewSpec, EvidenceLink, FlowEdge,
    FlowGraphSpec, FlowNode, FlowNodeStatus, VisualContractError, chart_manifest_digest)

HASH="a"*64
AS_OF="2026-12-11T08:00:00Z"

def evidence():
    return EvidenceLink("ev-1","src-1",HASH,"chart-geometry","1.0","VALID",AS_OF,("bar-1",))

def overlay():
    return ChartOverlay("trend-1","TRENDLINE","CONFIRMED","chart-geometry","1.0",
        ("ev-1",),{"x1":1,"y1":1.2,"x2":4,"y2":1.5},AS_OF,confidence_state="UNSCORED")

def chart():
    return ChartViewSpec("EURUSD","H1","dataset-1",HASH,AS_OF,"UTC",
        {"chart-geometry":"1.0"},(overlay(),),(evidence(),),"1.0")

def node(value):
    return FlowNode(value,"ENGINE",f"label.{value}",FlowNodeStatus.PASS)

class VisualContractTests(unittest.TestCase):
    def test_chart_manifest_is_stable_and_sha256(self):
        self.assertEqual(chart_manifest_digest(chart()),chart_manifest_digest(chart()))
        self.assertEqual(len(chart_manifest_digest(chart())),64)

    def test_chart_rejects_missing_and_future_evidence(self):
        with self.assertRaisesRegex(VisualContractError,"unknown_evidence"):
            replace(chart(),overlays=(replace(overlay(),evidence_ids=("missing",)),))
        with self.assertRaisesRegex(VisualContractError,"future_evidence"):
            replace(chart(),evidence=(replace(evidence(),as_of_utc="2026-12-11T08:00:01Z"),))

    def test_chart_rejects_dataset_mismatch_and_untrusted_overlay(self):
        with self.assertRaisesRegex(VisualContractError,"dataset_hash_mismatch"):
            replace(chart(),evidence=(replace(evidence(),dataset_hash="b"*64),))
        with self.assertRaisesRegex(VisualContractError,"not_allowlisted"):
            replace(overlay(),overlay_type="HTML_SCRIPT")

    def test_chart_rejects_nonfinite_geometry(self):
        with self.assertRaisesRegex(VisualContractError,"not_finite"):
            replace(overlay(),geometry={"price":float("nan")})

    def test_flow_graph_accepts_dag_and_rejects_cycle(self):
        valid=FlowGraphSpec("decision-flow",AS_OF,(node("data"),node("technical"),node("risk")),
            (FlowEdge("data","technical","INPUT"),FlowEdge("technical","risk","EVIDENCE")))
        self.assertEqual(len(valid.nodes),3)
        with self.assertRaisesRegex(VisualContractError,"cycle"):
            FlowGraphSpec("cycle",AS_OF,(node("a"),node("b")),
                (FlowEdge("a","b","DEPENDS"),FlowEdge("b","a","DEPENDS")))

    def test_flow_graph_rejects_unknown_nodes_and_evidence(self):
        with self.assertRaisesRegex(VisualContractError,"unknown_node"):
            FlowGraphSpec("dangling",AS_OF,(node("a"),),(FlowEdge("a","b","DEPENDS"),))
        with self.assertRaisesRegex(VisualContractError,"unknown_evidence"):
            FlowGraphSpec("bad-evidence",AS_OF,(node("a"),node("b")),
                (FlowEdge("a","b","EVIDENCE",evidence_ids=("missing",)),))

    def test_flow_self_edge_and_unknown_status_fail_closed(self):
        with self.assertRaisesRegex(VisualContractError,"self_edge"):
            FlowEdge("a","a","DEPENDS")
        self.assertEqual(FlowNodeStatus.UNKNOWN.value,"UNKNOWN")

if __name__=="__main__":
    unittest.main()
