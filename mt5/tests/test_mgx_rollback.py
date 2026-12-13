import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLLBACK = (ROOT / "mt5/scripts/mgx_rollback.ps1").read_text(encoding="utf-8")
UPDATER = (ROOT / "mt5/scripts/mgx_autoupdate.ps1").read_text(encoding="utf-8")


class RollbackScriptContractTests(unittest.TestCase):
    def test_supports_list_to_and_unpin(self):
        for needle in ("[switch]$List", "[string]$To = \"\"", "[switch]$Unpin", '$Which -eq "previous"'):
            self.assertIn(needle, ROLLBACK)

    def test_uses_the_updater_lock_and_log(self):
        self.assertIn('"mgx_autoupdate.lock"', ROLLBACK)
        self.assertIn("FileShare]::None", ROLLBACK)
        self.assertIn('"mgx_autoupdate.log"', ROLLBACK)

    def test_verifies_against_recorded_backup_hashes(self):
        self.assertIn('"backup_manifest.json"', ROLLBACK)
        self.assertIn("TAMPERED", ROLLBACK)
        self.assertIn("rollback REFUSED", ROLLBACK)
        self.assertIn('".mgxrb"', ROLLBACK)
        self.assertIn("[IO.File]::Replace($staged", ROLLBACK)

    def test_pins_after_rollback_and_updater_honours_pin(self):
        self.assertIn("pinned = $true", ROLLBACK)
        self.assertIn("$pinState.pinned -eq $true", UPDATER)
        self.assertIn("pinned, skipping", UPDATER)
        self.assertIn('"backup_manifest.json"', UPDATER)

    def test_never_stops_mt5_or_touches_risk_state(self):
        lowered = ROLLBACK.lower()
        for forbidden in ("stop-process", "taskkill", "kill(", "globalvariable", ".set", "mql5\\files"):
            self.assertNotIn(forbidden, lowered)
        self.assertIn("MGX_RiskState_", ROLLBACK)
        self.assertIn("Assert-SafeTarget", ROLLBACK)

    def test_only_four_known_ex5_files_are_allowed(self):
        for name in (
            "MGX_Risk_Manager.ex5",
            "MGX_TITAN_FX_Collector.ex5",
            "MGX_Initialize_Risk_State.ex5",
            "MGX_Reset_Drawdown_Lock.ex5",
        ):
            self.assertIn(name, ROLLBACK)

    def test_script_is_ascii(self):
        ROLLBACK.encode("ascii")


if __name__ == "__main__":
    unittest.main()
