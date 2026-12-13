from pathlib import Path
import re
import unittest

EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


def _function_body(name: str) -> str:
    start = EA.index(f"void {name}()")
    end = EA.index("//+------", start)
    return EA[start:end]


class DurableReloadAuditRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.refresh = _function_body("RefreshRiskState")
        start = self.refresh.index("if(!LoadOrMigrateRiskSnapshot())")
        self.failure = self.refresh[start:self.refresh.index("return;", start) + len("return;")]

    def test_rate_limit_guard_exists_with_bounded_interval(self):
        match = re.search(r"#define MGX_RELOAD_FAIL_AUDIT_INTERVAL_SEC (\d+)", EA)
        self.assertIsNotNone(match)
        self.assertGreaterEqual(int(match.group(1)), 1)
        self.assertLessEqual(int(match.group(1)), 300)
        for token in ("bool     durableReloadFailAuditActive=false;",
                      "datetime durableReloadFailLastAuditAt=0;",
                      "long     durableReloadFailSuppressed=0;"):
            self.assertIn(token, EA)

    def test_failure_stays_fail_closed_on_every_tick(self):
        # The fail-closed flag is set unconditionally, before any audit throttling.
        self.assertLess(self.failure.index("dailyStateHealthy=false;"),
                        self.failure.index("if(!durableReloadFailAuditActive"))
        self.assertTrue(self.failure.rstrip().endswith("return;"))
        self.assertNotIn("dailyStateHealthy=true", self.failure)

    def test_only_the_audit_write_is_throttled(self):
        guarded = self.failure[self.failure.index("if(!durableReloadFailAuditActive"):]
        self.assertIn('AuditEvent("DURABLE_RISK_STATE_RELOAD_FAILED",reloadFailDetails);', guarded)
        self.assertIn("reloadFailNow-durableReloadFailLastAuditAt>=MGX_RELOAD_FAIL_AUDIT_INTERVAL_SEC", guarded)
        self.assertIn("reloadFailNow<durableReloadFailLastAuditAt", guarded)
        self.assertIn("durableReloadFailSuppressed++;", guarded)
        self.assertIn("suppressed_repeats=", guarded)
        self.assertEqual(EA.count('"DURABLE_RISK_STATE_RELOAD_FAILED"'), 1)

    def test_reload_is_still_attempted_every_tick_and_state_resets_on_success(self):
        self.assertIn("if(!durableStateLoaded || !sharedRiskKeysPresent)", self.refresh)
        after = self.refresh[self.refresh.index(self.failure) + len(self.failure):]
        recovered = after[:after.index("dailyStateHealthy=true;")]
        self.assertIn("DURABLE_RISK_STATE_RELOAD_RECOVERED", recovered)
        self.assertIn("durableReloadFailAuditActive=false;", recovered)
        self.assertIn("durableReloadFailSuppressed=0;", recovered)

    def test_entry_gate_still_blocks_unhealthy_state_on_every_tick(self):
        on_tick = _function_body("OnTick")
        self.assertLess(on_tick.index("RefreshRiskState();"),
                        on_tick.index("if(!stateHealthy || !dailyStateHealthy"))

    def test_execution_locks_unchanged(self):
        self.assertIn("input bool               InpStartEnabled=false", EA)
        self.assertIn("input bool               InpAllowNewEntries=false", EA)


if __name__ == "__main__":
    unittest.main()
