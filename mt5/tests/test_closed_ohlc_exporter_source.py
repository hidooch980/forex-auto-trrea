from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "mt5" / "Experts" / "MGX_OHLC_ClosedBar_Exporter.mq5"


class ClosedOhlcExporterSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")

    def test_reads_only_closed_bars(self):
        self.assertIn("CopyRates(symbol,tf,1,InpBarsPerSeries,rates)", self.source)
        self.assertIn("CopyRates(symbol,tf,1,InpBarsPerSeries,rates)", self.source)  # shift 1 excludes the forming bar

    def test_has_explicit_timeframes_and_market_watch_scope(self):
        for token in ("PERIOD_M5", "PERIOD_M15", "PERIOD_M30", "PERIOD_H1",
                      "PERIOD_H4", "PERIOD_D1", "PERIOD_W1", "SymbolsTotal(true)"):
            self.assertIn(token, self.source)

    def test_server_offset_is_operator_configured_and_bounded(self):
        self.assertIn("InpServerUtcOffsetSeconds=0", self.source)
        self.assertIn("bar_time-InpServerUtcOffsetSeconds", self.source)
        self.assertIn("InpServerUtcOffsetSeconds < -50400", self.source)
        self.assertIn("InpOffsetEvidenceRef", self.source)
        self.assertIn("InpOffsetValidFromUtc", self.source)
        self.assertIn("InpOffsetValidUntilUtc", self.source)
        self.assertIn("utc_bar<g_offset_from || utc_bar>=g_offset_until", self.source)
        self.assertIn("InpBrokerServerId", self.source)
        self.assertIn("InpTerminalInstanceId", self.source)

    def test_identity_tokens_match_importer_safe_ascii_contract(self):
        self.assertIn("bool IsSafeIdentityToken(", self.source)
        self.assertIn("ch=='.' || ch=='_' || ch==':' || ch=='-'", self.source)
        self.assertIn("!IsSafeIdentityToken(InpBrokerServerId,2,96)", self.source)
        self.assertIn("!IsSafeIdentityToken(InpTerminalInstanceId,8,96)", self.source)
        self.assertIn("!IsSafeIdentityToken(InpOffsetEvidenceRef,1,512)", self.source)

    def test_schema_marks_closed_bar_and_tick_volume_semantics(self):
        for token in ('"bar_closed"', '"captured_at_utc"', '"BROKER_TICK"', '"true"'):
            self.assertIn(token, self.source)

    def test_read_only_no_trade_or_account_calls(self):
        forbidden = ("OrderSend(", "CTrade", "PositionSelect(", "AccountInfo",
                     "HistorySelect(", "MqlTradeRequest")
        for token in forbidden:
            self.assertNotIn(token, self.source)

    def test_local_output_path_and_no_network_api(self):
        self.assertIn("MGX/market_data/closed_ohlc_v2.csv", self.source)
        for token in ("WebRequest(", "SocketCreate(", "SendFTP("):
            self.assertNotIn(token, self.source)


if __name__ == "__main__":
    unittest.main()
