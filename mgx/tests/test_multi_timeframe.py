import unittest
from mgx.visual_contracts import ChartOverlay, ChartViewSpec, EvidenceLink, VisualContractError
from mgx.multi_timeframe import build_multi_timeframe_report

HASH="a"*64
def view(tf,price,when="2026-12-11T00:00:00Z"):
    ev=EvidenceLink("ev-"+tf,"source-"+tf,HASH,"structure","1","VALID",when,("bar-1",))
    overlay=ChartOverlay("pivot-"+tf,"PIVOT","CONFIRMED","structure","1",("ev-"+tf,),{"kind":"low","price":price,"index":1},when)
    return ChartViewSpec("EURUSD",tf,"dataset-"+tf,HASH,when,"UTC",{"structure":"1"},(overlay,),(ev,),"1")

class MultiTimeframeTests(unittest.TestCase):
    def test_clusters_levels_across_timeframes_and_preserves_evidence(self):
        report=build_multi_timeframe_report((view("H1",1.1000),view("H4",1.1005),view("D1",1.12)),as_of_utc="2026-12-11T00:00:00Z",tolerance_fraction=.001)
        self.assertEqual(len(report.clusters),1)
        self.assertEqual(report.clusters[0].timeframes,("H1","H4"))
        self.assertEqual(set(report.clusters[0].evidence_ids),{"ev-H1","ev-H4"})
        self.assertIn("NO_CALIBRATED_PROBABILITY",report.warnings)

    def test_rejects_mixed_symbol_and_duplicate_timeframe(self):
        with self.assertRaisesRegex(VisualContractError,"symbol_mismatch"):
            build_multi_timeframe_report((view("H1",1.1),ChartViewSpec("GBPUSD","H4","d",HASH,"2026-12-11T00:00:00Z","UTC",{"s":"1"},(),(),"1")),as_of_utc="2026-12-11T00:00:00Z")
        with self.assertRaisesRegex(VisualContractError,"duplicate_timeframe"):
            build_multi_timeframe_report((view("H1",1.1),view("H1",1.1)),as_of_utc="2026-12-11T00:00:00Z")

    def test_rejects_future_view(self):
        with self.assertRaisesRegex(VisualContractError,"after_cutoff"):
            build_multi_timeframe_report((view("H1",1.1,"2026-12-12T00:00:00Z"),),as_of_utc="2026-12-11T00:00:00Z")

if __name__=="__main__":
    unittest.main()
