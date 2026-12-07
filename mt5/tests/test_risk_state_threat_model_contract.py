from pathlib import Path
import unittest

EA_PATH = Path("mt5/Experts/MGX_Risk_Manager.mq5")
INIT_PATH = Path("mt5/Scripts/MGX_Initialize_Risk_State.mq5")
THREAT_MODEL_PATH = Path("docs/MGX_MT5_RISK_STATE_THREAT_MODEL_2026-12-07.md")

EA = EA_PATH.read_text(encoding="utf-8")
INITIALIZER = INIT_PATH.read_text(encoding="utf-8")
THREAT_MODEL = THREAT_MODEL_PATH.read_text(encoding="utf-8")


class RiskStateThreatModelContractTests(unittest.TestCase):
    def test_snapshot_is_scoped_and_has_explicit_format_marker(self):
        self.assertIn("MGX_RISK_STATE_V1", EA)
        self.assertIn("ACCOUNT_LOGIN", EA)
        self.assertIn("InpMagicNumber", EA)
        self.assertIn("ACCOUNT_SERVER", EA)
        self.assertIn("ACCOUNT_CURRENCY", EA)

    def test_existing_corrupt_state_is_not_treated_as_fresh_state(self):
        self.assertIn("if(exists)", EA)
        self.assertIn("ok=ReadRiskSnapshotUnlocked", EA)
        self.assertIn("else\\n      ok=false", EA)
        self.assertIn("Never import unscoped legacy globals", EA)

    def test_snapshot_write_uses_temp_flush_and_move(self):
        writer = EA[EA.index("bool WriteRiskSnapshotUnlocked()"):
                    EA.index("bool LoadOrMigrateRiskSnapshot()")]
        self.assertIn(".tmp", writer)
        self.assertIn("FileFlush(handle)", writer)
        self.assertIn("FileClose(handle)", writer)
        self.assertIn("FileMove(", writer)

    def test_initializer_requires_confirmation_and_never_overwrites(self):
        self.assertIn("InpConfirmInitialState=false", INITIALIZER)
        self.assertIn("InpBootstrapApprovalPhrase", INITIALIZER)
        self.assertIn("if(!InpConfirmInitialState || InpBootstrapApprovalPhrase!=approval)", INITIALIZER)
        self.assertIn("A durable risk-state file already exists; it will never be overwritten", INITIALIZER)
        self.assertNotIn("FILE_REWRITE", INITIALIZER)

    def test_network_and_order_execution_are_absent_from_state_components(self):
        for source in (EA, INITIALIZER):
            for forbidden in ("WebRequest(", "SocketCreate(", "SocketConnect(",
                              "https://", "OrderSend("):
                self.assertNotIn(forbidden, source)

    def test_document_explicitly_disclaims_authentication_and_anti_rollback(self):
        self.assertIn("not cryptographic authentication", THREAT_MODEL)
        self.assertIn("There is no trusted anti-rollback anchor", THREAT_MODEL)
        self.assertIn("have not been tested in a live MT5 terminal", THREAT_MODEL)
        self.assertIn("No live trading", THREAT_MODEL)


if __name__ == "__main__":
    unittest.main()
