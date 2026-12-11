from pathlib import Path
import unittest

SCRIPT = Path("mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5").read_text(encoding="utf-8")
EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


def function_block(source, signature):
    start = source.index(signature)
    end = source.index("\n  }", start) + len("\n  }")
    return source[start:end]


class DrawdownLockResetScriptTests(unittest.TestCase):
    def test_requires_explicit_approval_and_all_eas_detached(self):
        self.assertIn("InpConfirmReset=false", SCRIPT)
        self.assertIn("InpConfirmAllEAsDetached=false", SCRIPT)
        self.assertIn("InpApprovalPhrase", SCRIPT)
        self.assertIn("MGX_RESET_DRAWDOWN_LOCK_", SCRIPT)
        self.assertIn("if(!InpConfirmReset || !InpConfirmAllEAsDetached", SCRIPT)

    def test_reset_requires_flat_hedging_account(self):
        self.assertIn("ACCOUNT_MARGIN_MODE_RETAIL_HEDGING", SCRIPT)
        self.assertIn("ACCOUNT_CURRENCY", SCRIPT)
        self.assertIn("if(PositionsTotal()>0 || OrdersTotal()>0)", SCRIPT)
        self.assertIn("Close all account positions and pending orders", SCRIPT)

    def test_accepts_scoped_v2_legacy_or_v3_sha256_snapshot(self):
        self.assertIn('fields[0]!="MGX_RISK_STATE_V2"', SCRIPT)
        self.assertIn('fields[0]!="MGX_RISK_STATE_V3"', SCRIPT)
        self.assertIn('fields[0]=="MGX_RISK_STATE_V3"', SCRIPT)
        self.assertIn("LegacyRiskStateChecksum(payload)", SCRIPT)
        self.assertIn("fields[1]!=(string)AccountInfoInteger(ACCOUNT_LOGIN)", SCRIPT)
        self.assertIn("fields[2]!=(string)InpMagicNumber", SCRIPT)
        self.assertIn("fields[3]!=RiskScopeHash()", SCRIPT)
        self.assertIn('fields[8]!="1"', SCRIPT)
        self.assertIn("RiskStateChecksum(payload)", SCRIPT)
        self.assertIn("CryptEncode(CRYPT_HASH_SHA256,data,key,digest)", SCRIPT)

    def test_preserves_peak_and_daily_lock_and_clears_only_dd_latch(self):
        self.assertIn('fields[4]+"|"+fields[5]+"|"+fields[6]+"|"+fields[7]+"|0"', SCRIPT)
        self.assertIn('fields[4],fields[5],fields[6],fields[7],"0"', SCRIPT)
        self.assertIn('GlobalVariableSet(ddKey,0.0)', SCRIPT)
        self.assertNotIn('GlobalVariableSet("MGX_EA_', SCRIPT)

    def test_uses_exclusive_lock_and_atomic_snapshot_replacement(self):
        self.assertIn("FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON", SCRIPT)
        self.assertIn("FileCopy(stateName,FILE_COMMON,backupName,FILE_COMMON)", SCRIPT)
        self.assertIn("FileIsExist(backupName,FILE_COMMON)", SCRIPT)
        self.assertLess(SCRIPT.index("FileCopy(stateName"), SCRIPT.index("FileMove(tempName"))
        self.assertIn("FileFlush(out)", SCRIPT)
        self.assertIn("FileMove(tempName,FILE_COMMON,stateName,FILE_COMMON|FILE_REWRITE)", SCRIPT)

    def test_pre_reset_backup_must_be_byte_identical_before_replacement(self):
        self.assertIn("bool FilesAreByteIdentical(", SCRIPT)
        self.assertIn("FileReadArray(first,firstBytes,0,(uint)firstSize)", SCRIPT)
        self.assertIn("FileReadArray(second,secondBytes,0,(uint)secondSize)", SCRIPT)
        self.assertIn("firstBytes[i]!=secondBytes[i]", SCRIPT)
        self.assertIn("!FilesAreByteIdentical(stateName,backupName)", SCRIPT)
        self.assertLess(SCRIPT.index("!FilesAreByteIdentical(stateName,backupName)"),
                        SCRIPT.index("FileMove(tempName,FILE_COMMON,stateName,FILE_COMMON|FILE_REWRITE)"))
        self.assertIn("Pre-reset backup is missing, truncated or differs", SCRIPT)

    def test_reset_script_uses_same_scope_and_checksum_as_ea(self):
        for signature in ("string RiskScopeHash()", "string RiskStateChecksum(const string payload)"):
            self.assertEqual(function_block(EA, signature), function_block(SCRIPT, signature))

    def test_has_no_network_or_order_execution(self):
        for forbidden in ("WebRequest(", "SocketCreate(", "SocketConnect(",
                          "OrderSend(", "trade.Buy(", "trade.Sell(",
                          "https://", "http://"):
            self.assertNotIn(forbidden, SCRIPT)


if __name__ == "__main__":
    unittest.main()
