from pathlib import Path
import unittest

SCRIPT = Path("mt5/scripts/compile_local.ps1").read_text(encoding="utf-8")


class LocalMetaEditorCompileScriptTests(unittest.TestCase):
    def test_compiles_both_experts_by_default(self):
        self.assertIn("MGX_Risk_Manager.mq5", SCRIPT)
        self.assertIn("MGX_Order_Lifecycle.mqh", SCRIPT)
        self.assertIn("Copy-Item -LiteralPath $resolvedInclude", SCRIPT)
        self.assertIn("MGX_TITAN_FX_Collector.mq5", SCRIPT)
        self.assertIn("foreach ($sourcePath in $SourcePaths)", SCRIPT)

    def test_compiles_risk_state_scripts_by_default(self):
        self.assertIn("MGX_Initialize_Risk_State.mq5", SCRIPT)
        self.assertIn("MGX_Reset_Drawdown_Lock.mq5", SCRIPT)

    def test_param_defaults_never_use_psscriptroot(self):
        param_block = SCRIPT[SCRIPT.index("param("):SCRIPT.index("$ErrorActionPreference")]
        self.assertNotIn("PSScriptRoot", param_block)
        self.assertIn("Split-Path -Parent $MyInvocation.MyCommand.Path", SCRIPT)
        self.assertIn("$SourcePaths.Count -eq 0", SCRIPT)

    def test_accepts_metaeditor_exit_code_0_or_1_only_with_zero_error_log_and_nonempty_ex5(self):
        self.assertIn("$metaEditorExitCode -ne 0 -and $metaEditorExitCode -ne 1", SCRIPT)
        self.assertIn("(Get-Item -LiteralPath $compiledPath).Length -le 0", SCRIPT)
        self.assertIn("metaeditor_exit_code=$metaEditorExitCode", SCRIPT)
        self.assertIn("error_count=0", SCRIPT)
        self.assertIn("warning_count=$warningCount", SCRIPT)

    def test_requires_exact_zero_error_summary_and_ex5_output(self):
        self.assertIn("$zeroErrorSummary", SCRIPT)
        self.assertIn(r"^\s*(?:Result:\s*)?0\s+errors?\s*,\s*\d+\s+warnings?(?:\b.*)?$", SCRIPT)
        self.assertNotIn("(?i)0\\s+errors?", SCRIPT)
        self.assertIn("Test-Path -LiteralPath $compiledPath", SCRIPT)
        self.assertIn("Get-FileHash -LiteralPath $destination -Algorithm SHA256", SCRIPT)

    def test_manifest_records_lifecycle_include_sha256(self):
        self.assertIn("lifecycle_include_sha256=", SCRIPT)
        self.assertIn("Get-FileHash -LiteralPath (Join-Path $scriptDir", SCRIPT)
        self.assertIn("MGX_Order_Lifecycle.mqh", SCRIPT)

    def test_does_not_deploy_or_connect_to_broker(self):
        for forbidden in ("WebRequest(", "SocketConnect(", "OrderSend(",
                          "Start-Process.*terminal", "https://"):
            self.assertNotIn(forbidden, SCRIPT)

    def test_build_uses_unique_staging_and_never_deletes_or_overwrites_prior_outputs(self):
        self.assertIn("$stagingDir", SCRIPT)
        self.assertIn("$buildId", SCRIPT)
        self.assertIn("Copy-Item -LiteralPath $source -Destination $stagedSource", SCRIPT)
        self.assertIn("Copy-Item -LiteralPath $compiledPath -Destination $destination", SCRIPT)
        self.assertIn("finally", SCRIPT)
        self.assertNotIn("Remove-Item -LiteralPath $compiledPath", SCRIPT)
        self.assertNotIn("Remove-Item -LiteralPath $logPath", SCRIPT)
        self.assertNotIn("Copy-Item -LiteralPath $compiledPath -Destination $destination -Force", SCRIPT)

    def test_script_has_one_finally_and_no_non_whitespace_after_final_brace(self):
        self.assertEqual(SCRIPT.count("finally {"), 1)
        last_brace = SCRIPT.rfind("}")
        self.assertGreaterEqual(last_brace, 0)
        self.assertEqual(SCRIPT[last_brace + 1:].strip(), "")


if __name__ == "__main__":
    unittest.main()
