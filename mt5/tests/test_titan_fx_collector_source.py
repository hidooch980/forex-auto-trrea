from pathlib import Path
import unittest

COLLECTOR = Path("mt5/Experts/MGX_TITAN_FX_Collector.mq5").read_text(encoding="utf-8")


class TitanFXCollectorSourceTests(unittest.TestCase):
    def test_source_braces_are_balanced(self):
        self.assertEqual(COLLECTOR.count("{"), COLLECTOR.count("}"))

    def test_collector_is_read_only(self):
        for forbidden in ("OrderSend(", "CTrade", "PositionModify(", "PositionClose(",
                          "OrderDelete(", "TRADE_ACTION_DEAL", "TRADE_ACTION_PENDING"):
            self.assertNotIn(forbidden, COLLECTOR)

    def test_captures_chart_ticks_and_market_watch_quotes(self):
        self.assertIn("void OnTick()", COLLECTOR)
        self.assertIn("void OnTimer()", COLLECTOR)
        self.assertIn("SymbolsTotal(true)", COLLECTOR)
        self.assertIn("SymbolInfoTick(symbol,tick)", COLLECTOR)
        self.assertIn('CaptureSymbol(_Symbol,"ON_TICK")', COLLECTOR)
        self.assertIn('"POLL_LATEST"', COLLECTOR)

    def test_records_market_timestamps_and_quote_fields_without_account_identity(self):
        for field in ("time_msc", "TimeTradeServer()", "TimeGMT()", "serverUtcOffsetSeconds", "tick.bid", "tick.ask",
                      "tick.last", "tick.volume", "tick.volume_real", "tick.flags"):
            self.assertIn(field, COLLECTOR)
        for forbidden in ("AccountInfo", "ACCOUNT_SERVER", "ACCOUNT_LOGIN", "broker_server"):
            self.assertNotIn(forbidden, COLLECTOR)

    def test_receive_timestamp_is_iso8601_utc_for_python_importer(self):
        start = COLLECTOR.index("string UtcTimestamp(datetime value)")
        end = COLLECTOR.index("string TickSignature(", start)
        formatter = COLLECTOR[start:end]
        self.assertIn('StringReplace(timestamp,".","-")', formatter)
        self.assertIn('StringReplace(timestamp," ","T")', formatter)
        self.assertIn('return(timestamp+"Z")', formatter)

    def test_server_utc_offset_is_recorded_per_quote(self):
        self.assertIn("server_utc_offset_seconds", COLLECTOR)
        self.assertIn("long serverUtcOffsetSeconds=(long)(serverNow-utcNow)", COLLECTOR)
        self.assertIn('(string)serverUtcOffsetSeconds,UtcTimestamp(utcNow)', COLLECTOR)
        self.assertIn("serverUtcOffsetSeconds < -50400", COLLECTOR)
        self.assertIn("serverUtcOffsetSeconds > 50400", COLLECTOR)

    def test_fx_classification_uses_terminal_metadata(self):
        self.assertIn("SYMBOL_TRADE_CALC_MODE", COLLECTOR)
        self.assertIn("SYMBOL_CALC_MODE_FOREX", COLLECTOR)
        self.assertIn("SYMBOL_CALC_MODE_FOREX_NO_LEVERAGE", COLLECTOR)

    def test_csv_is_local_and_append_only(self):
        self.assertIn('InpOutputFile="MGX/market_data/quotes.csv"', COLLECTOR)
        self.assertIn("FILE_READ|FILE_WRITE|FILE_CSV|FILE_SHARE_READ|FILE_ANSI", COLLECTOR)
        self.assertIn("FileSeek(g_file,0,SEEK_END)", COLLECTOR)
        self.assertIn("FileFlush(g_file)", COLLECTOR)

    def test_timer_does_not_consume_chart_symbol_on_tick_signature(self):
        timer = COLLECTOR[COLLECTOR.index("void OnTimer()"):]
        self.assertIn("if(InpCollectChartSymbol && symbol==_Symbol)", timer)
        self.assertNotIn('CaptureSymbol(_Symbol,"POLL_LATEST")', timer)
        self.assertIn('CaptureSymbol(_Symbol,"ON_TICK")', COLLECTOR)

    def test_sampling_limit_is_explicit(self):
        self.assertIn("InpPollMilliseconds=250", COLLECTOR)
        self.assertIn("POLL_LATEST", COLLECTOR)
        self.assertIn("ON_TICK", COLLECTOR)

    def test_csv_header_write_failure_closes_handle_and_fails_open(self):
        self.assertIn("uint headerWritten=FileWrite(g_file", COLLECTOR)
        self.assertIn("if(headerWritten==0)", COLLECTOR)
        self.assertIn("FileClose(g_file)", COLLECTOR)
        self.assertIn("g_file=INVALID_HANDLE", COLLECTOR)

    def test_legacy_csv_header_is_validated_before_append(self):
        self.assertIn("bool ExistingHeaderMatches()", COLLECTOR)
        self.assertIn("else if(!ExistingHeaderMatches())", COLLECTOR)
        self.assertIn("Refusing to append", COLLECTOR)
        self.assertIn('"schema_version","source","symbol","calc_mode"', COLLECTOR)
        self.assertIn("return(false)", COLLECTOR)

    def test_write_failure_closes_and_reopens_file_before_resuming(self):
        self.assertIn("g_write_failed=true", COLLECTOR)
        self.assertIn("FileClose(g_file)", COLLECTOR)
        self.assertIn("if(!OpenOutput())", COLLECTOR)
        self.assertIn("g_write_failed=false", COLLECTOR)
        self.assertIn("if(g_write_failed || !OpenOutput())", COLLECTOR)

    def test_symbol_arrays_roll_back_on_partial_resize_failure(self):
        self.assertIn("if(ArrayResize(g_last_signatures,n+1)!=n+1)", COLLECTOR)
        self.assertIn("ArrayResize(g_symbols,n);", COLLECTOR)

    def test_no_network_or_remote_data_egress(self):
        for forbidden in ("WebRequest(", "SocketCreate(", "SocketConnect(",
                          "SocketSend(", "InternetOpen(", "SendFTP(", "SendMail(",
                          "http://", "https://"):
            self.assertNotIn(forbidden, COLLECTOR)

    def test_no_account_financial_or_identity_fields_are_collected(self):
        for forbidden in ("ACCOUNT_BALANCE", "ACCOUNT_EQUITY", "ACCOUNT_MARGIN",
                          "ACCOUNT_FREEMARGIN", "ACCOUNT_CREDIT", "ACCOUNT_LOGIN",
                          "ACCOUNT_LEVERAGE", "ACCOUNT_PROFIT", "ACCOUNT_SERVER"):
            self.assertNotIn(forbidden, COLLECTOR)


    def test_existing_header_requires_exact_column_count(self):
        start = COLLECTOR.index("bool ExistingHeaderMatches()")
        end = COLLECTOR.index("bool OpenOutput()", start)
        header_check = COLLECTOR[start:end]
        self.assertIn("FileIsLineEnding(reader)", header_check)
        self.assertIn("if(matches && !FileIsLineEnding(reader))", header_check)
        self.assertIn("extra legacy columns", header_check)


if __name__ == "__main__":
    unittest.main()
