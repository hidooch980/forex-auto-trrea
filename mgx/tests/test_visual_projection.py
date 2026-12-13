import unittest
from datetime import datetime, timezone

from mgx.capability_adapters import MarketResearchContext
from mgx.orchestrator import ResearchRequest
from mgx.visual_projection import build_chart_view_from_request
from mgx.visual_contracts import VisualContractError

class ProjectionTests(unittest.TestCase):
    def make_request(self):
        bars=[]
        start=1765000000
        closes=[100,101,102,101,100,99,98,99,100,101,102,103,102,101,100,99,98,99,100,101,102,103,104,103,102,101,100,99,100,101,102,103]
        for i,close in enumerate(closes):
            bars.append({"time":start+i*3600,"open":close-0.2,"high":close+0.6,
                         "low":close-0.6,"close":close,"volume":100+i})
        as_of=datetime.fromtimestamp(bars[-1]["time"],tz=timezone.utc).isoformat().replace("+00:00","Z")
        context=MarketResearchContext(
            market_source_id="source-1",market_dataset_id="dataset-1",
            closed_bars=tuple(bars),news_dataset_id="news-dataset-1",
            news_articles=tuple(), market_data_max_age_seconds=200000,
            expected_interval_seconds=3600,
        )
        return ResearchRequest(
            request_id="req-1",instrument_id="EURUSD",hall_id="FX",
            as_of_utc=as_of,market_context=context,
        )

    def test_projection_preserves_evidence_and_no_trade_authority(self):
        view=build_chart_view_from_request(self.make_request(),symbol="EURUSD",timeframe="H1")
        self.assertEqual(view.dataset_id,"dataset-1")
        self.assertEqual(len(view.evidence),1)
        self.assertTrue(all(x.evidence_ids==("ev-market-structure",) for x in view.overlays))
        self.assertTrue(all(x.confidence_state=="UNSCORED" for x in view.overlays))
        self.assertTrue(any(x.overlay_type=="PIVOT" for x in view.overlays))

    def test_projection_rejects_future_bar(self):
        request=self.make_request()
        request=ResearchRequest(
            request_id=request.request_id,instrument_id=request.instrument_id,
            hall_id=request.hall_id,as_of_utc="2020-01-01T00:00:00Z",
            market_context=request.market_context,
        )
        with self.assertRaisesRegex(VisualContractError,"after_as_of"):
            build_chart_view_from_request(request,symbol="EURUSD",timeframe="H1")


    def test_projection_rejects_invalid_ohlc(self):
        request=self.make_request()
        bars=list(request.market_context.closed_bars)
        bars[8]=dict(bars[8],high=bars[8]["low"]-1)
        context=MarketResearchContext(
            market_source_id=request.market_context.market_source_id,
            market_dataset_id=request.market_context.market_dataset_id,
            closed_bars=tuple(bars),news_dataset_id=request.market_context.news_dataset_id,
            news_articles=tuple(),market_data_max_age_seconds=200000,
            expected_interval_seconds=3600,
        )
        invalid=ResearchRequest(request.request_id,request.instrument_id,request.hall_id,
                                request.as_of_utc,market_context=context)
        with self.assertRaisesRegex(VisualContractError,"market_data_quality_rejected"):
            build_chart_view_from_request(invalid,symbol="EURUSD",timeframe="H1")

    def test_projection_rejects_out_of_order_bars(self):
        request=self.make_request()
        bars=list(request.market_context.closed_bars)
        bars[8],bars[9]=bars[9],bars[8]
        context=MarketResearchContext(
            market_source_id=request.market_context.market_source_id,
            market_dataset_id=request.market_context.market_dataset_id,
            closed_bars=tuple(bars),news_dataset_id=request.market_context.news_dataset_id,
            news_articles=tuple(),market_data_max_age_seconds=200000,
            expected_interval_seconds=3600,
        )
        invalid=ResearchRequest(request.request_id,request.instrument_id,request.hall_id,
                                request.as_of_utc,market_context=context)
        with self.assertRaisesRegex(VisualContractError,"market_data_quality_rejected"):
            build_chart_view_from_request(invalid,symbol="EURUSD",timeframe="H1")

    def test_projection_rejects_invalid_timeframe(self):
        with self.assertRaisesRegex(VisualContractError,"timeframe_invalid"):
            build_chart_view_from_request(self.make_request(),symbol="EURUSD",timeframe="H2")

if __name__=="__main__":
    unittest.main()
