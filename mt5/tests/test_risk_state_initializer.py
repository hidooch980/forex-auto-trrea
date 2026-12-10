from pathlib import Path
import unittest

SCRIPT = Path("mt5/Scripts/MGX_Initialize_Risk_State.mq5").read_text(encoding="utf-8")
EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


def function_block(source, signature):
    start = source.index(signature)
    end = source.index("\n  }", start) + len("\n  }")
    return source[start:end]


class RiskStateInitializerTests(unittest.TestCase):
    def test_requires_two_explicit_confirmation_inputs(self):
        self.assertIn("InpConfirmInitialState=false", SCRIPT)
        self.assertIn("InpBootstrapApprovalPhrase", SCRIPT)
        self.assertIn("if(!InpConfirmInitialState || InpBootstrapApprovalPhrase!=approval)", SCRIPT)
        self.assertIn("InpHistoricalPeakEquity=0.0", SCRIPT)
        self.assertIn("InpHistoricalPeakEquity<equity", SCRIPT)
        self.assertIn("RiskScopeHash()", SCRIPT)
        self.assertIn("ulong hashA=2166136261", SCRIPT)
        self.assertIn("ulong hashB=2246822519", SCRIPT)

    def test_initializer_and_ea_share_identical_scope_and_checksum_algorithms(self):
        for signature in ("string RiskScopeHash()", "string RiskStateChecksum(const string payload)"):
            self.assertEqual(function_block(EA, signature), function_block(SCRIPT, signature))

    def test_state_is_scoped_to_account_and_magic(self):
        self.assertIn("ACCOUNT_LOGIN", SCRIPT)
        self.assertIn("InpMagicNumber", SCRIPT)
        self.assertIn("MGX_RiskState_", SCRIPT)

    def test_bootstrap_daily_lock_defaults_to_fail_closed(self):
        self.assertIn("InpInitialDailyLock=true", SCRIPT)
        self.assertIn('(InpInitialDailyLock ? "1" : "0")', SCRIPT)
        self.assertIn("brokerNow<=0", SCRIPT)

    def test_existing_state_is_never_overwritten(self):
        self.assertIn("FileIsExist(stateName,FILE_COMMON)", SCRIPT)
        self.assertIn("initialization refused. A durable risk-state file already exists", SCRIPT)
        self.assertIn("FileMove(tempName,FILE_COMMON,stateName,FILE_COMMON)", SCRIPT)
        self.assertNotIn("FILE_REWRITE", SCRIPT)

    def test_uses_exclusive_lock_checksum_and_flush(self):
        self.assertIn("FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON", SCRIPT)
        self.assertIn("RiskStateChecksum(payload)", SCRIPT)
        self.assertIn("CryptEncode(CRYPT_HASH_SHA256,data,key,digest)", SCRIPT)
        self.assertIn("FileFlush(handle)", SCRIPT)

    def test_has_no_network_or_order_execution(self):
        for forbidden in ("WebRequest(", "SocketCreate(", "SocketConnect(",
                          "OrderSend(", "trade.Buy(", "trade.Sell(", "https://"):
            self.assertNotIn(forbidden, SCRIPT)


    def test_initializer_rejects_non_hedging_accounts(self):
        self.assertIn("ACCOUNT_MARGIN_MODE_RETAIL_HEDGING", SCRIPT)
        self.assertIn(
            "AccountInfoInteger(ACCOUNT_MARGIN_MODE)!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING",
            SCRIPT,
        )

    def test_initializer_writes_v3_sha256_with_separate_drawdown_lock(self):
        self.assertIn("InpInitialDrawdownLock=false", SCRIPT)
        self.assertIn("MGX_RISK_STATE_V3", SCRIPT)
        self.assertIn('InpInitialDrawdownLock ? "1" : "0"', SCRIPT)
        self.assertIn('InpInitialDailyLock ? "1" : "0"', SCRIPT)


if __name__ == "__main__":
    unittest.main()
