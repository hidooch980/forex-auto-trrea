from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
WORKFLOW=(ROOT/".github/workflows/mgx-mt5-ea.yml").read_text(encoding="utf-8")
CI_WORKFLOW=(ROOT/".github/workflows/ci.yml").read_text(encoding="utf-8")

class ReleaseArtifactScopeTests(unittest.TestCase):
    def test_artifact_packages_only_canonical_mgx_ea(self):
        self.assertIn("mt5/Experts/MGX_Risk_Manager.mq5",WORKFLOW)
        self.assertIn("MGX_Reset_Drawdown_Lock.mq5",WORKFLOW)
        self.assertIn("test_risk_state_reset_script.py",WORKFLOW)
        self.assertIn("test_mql5_compile_script.py",WORKFLOW)
        self.assertIn("MGX_MT5_RISK_STATE_THREAT_MODEL_2026-12-07.md",WORKFLOW)
        self.assertNotIn("zip -r dist/MGX_MT5_EA_Source.zip mt5",WORKFLOW)
        self.assertNotIn("mt5/Experts/ForexAIHybridScalper.mq5",WORKFLOW)

    def test_ci_verification_bundle_includes_both_risk_state_scripts_and_contracts(self):
        self.assertIn("MGX_Initialize_Risk_State.mq5", CI_WORKFLOW)
        self.assertIn("MGX_Reset_Drawdown_Lock.mq5", CI_WORKFLOW)
        self.assertIn("MGX_Order_Lifecycle.mqh dist/package/mt5/Experts/", CI_WORKFLOW)
        self.assertIn("MGX_Order_Lifecycle.mqh dist/package/mt5/Experts/", WORKFLOW)
        self.assertIn("test_risk_state_reset_script.py", CI_WORKFLOW)
        self.assertIn("test_risk_state_threat_model_contract.py", CI_WORKFLOW)
        self.assertIn("test_release_artifact_scope.py", CI_WORKFLOW)
        self.assertIn("MGX_MT5_RISK_STATE_THREAT_MODEL_2026-12-07.md", CI_WORKFLOW)

    def test_legacy_ea_is_not_in_release_copy_commands(self):
        copy_lines=[line for line in WORKFLOW.splitlines() if line.strip().startswith("cp ")]
        self.assertTrue(copy_lines)
        self.assertFalse(any("ForexAIHybridScalper" in line for line in copy_lines))

if __name__=="__main__": unittest.main()
