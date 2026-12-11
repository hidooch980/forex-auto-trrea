import unittest
from dataclasses import dataclass
from datetime import datetime, timezone

from mgx.visual_projection import build_chart_view_from_request
from mgx.visual_contracts import VisualContractError

@dataclass
class Context:
    market_dataset_id: str
    market_source_id: str
    closed_bars: tuple

@dataclass
class Request:
    request_id: str
    as_of_utc: str
    context: object

class ProjectionTests(unittest.TestCase):
    def make_request(self):
        bars=[]
        start=1765000000
        # Deterministic oscillating closed bars with enough history for pivots.
        closes=[100,101,102,101,100,99,98,99,100,101,102,103,102,101,100,99,98,99,100,101,102,103,104,103,102,101,100,99,100,101,102,103]
        for i,close in enumerate(closes):
            bars.append({"time":start+i*3600,"open":close-0.2,"high":close+0.6,
                         "low":close-0.6,"close":close,"volume":100+i})
        as_of=datetime.fromtimestamp(bars[-1]["time"],tz=timezone.utc).isoformat().replace("+00:00","Z")
        return Request("req-1",as_of,Context("dataset-1","source-1",tuple(bars)))

    def test_projection_preserves_evidence_and_no_trade_authority(self):
        view=build_chart_view_from_request(self.make_request(),symbol="EURUSD",timeframe="H1")
        self.assertEqual(view.dataset_id,"dataset-1")
        self.assertEqual(len(view.evidence),1)
        self.assertTrue(all(x.evidence_ids==("ev-market-structure",) for x in view.overlays))
        self.assertTrue(all(x.confidence_state=="UNSCORED" for x in view.overlays))
        self.assertTrue(any(x.overlay_type=="PIVOT" for x in view.overlays))

    def test_projection_rejects_future_bar(self):
        request=self.make_request()
        request.as_of_utc="2020-01-01T00:00:00Z"
        with self.assertRaisesRegex(VisualContractError,"after_as_of"):
            build_chart_view_from_request(request,symbol="EURUSD",timeframe="H1")

    def test_projection_rejects_invalid_timeframe(self):
        with self.assertRaisesRegex(VisualContractError,"timeframe_invalid"):
            build_chart_view_from_request(self.make_request(),symbol="EURUSD",timeframe="H2")

if __name__=="__main__":
    unittest.main()
