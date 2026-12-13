from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
EA = (ROOT / "mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
SCRIPT = (ROOT / "mt5/Scripts/MGX_Initialize_Risk_State.mq5").read_text(encoding="utf-8")
TRACKER = (ROOT / "mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md").read_text(encoding="utf-8")
PRESET = ROOT / "mt5/presets/MGX_G3_tester_riskstate_autoinit.set"


def block(source, signature):
    start = source.index(signature)
    end = source.index("\n  }\n", start) + len("\n  }\n")
    return source[start:end]


AUTO_INIT = block(EA, "void TesterAutoInitRiskState()")
ON_INIT = block(EA, "int OnInit()")
ON_TICK = block(EA, "void OnTick()")


class TesterAutoInitDefaultsAndLocksTests(unittest.TestCase):
    def test_opt_in_input_exists_once_and_defaults_false(self):
        decls = re.findall(r"^input\s+bool\s+InpTesterAutoInitRiskState\s*=\s*(\w+);", EA, re.M)
        self.assertEqual(decls, ["false"])

    def test_execution_lock_defaults_unchanged(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertRegex(EA, r"input bool\s+InpStartEnabled=false;")
        self.assertRegex(EA, r"input bool\s+InpAllowNewEntries=false;")
        self.assertRegex(EA, r"input ENUM_MGX_ACCOUNT_PROFILE InpAccountProfile=MGX_PROFILE_DEMO;")

    def test_hedging_only_check_still_returns_init_failed(self):
        idx = ON_INIT.index("if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)")
        self.assertIn("return(INIT_FAILED);", ON_INIT[idx:idx + 400])
        self.assertLess(idx, ON_INIT.index("TesterAutoInitRiskState();"))

    def test_runtime_enabled_expression_unchanged_and_auto_init_never_touches_locks(self):
        self.assertIn(
            "runtimeEnabled=MGX_EXECUTION_BUILD_ENABLED && InpStartEnabled && InpAllowNewEntries &&\n"
            "                  accountProfileAllowsValidation;",
            ON_INIT,
        )
        for forbidden in ("runtimeEnabled", "InpStartEnabled", "InpAllowNewEntries",
                          "MGX_EXECUTION_BUILD_ENABLED", "accountProfileAllowsValidation",
                          "stateHealthy=true", "dailyStateHealthy=true", "PAUSED", "pauseKey",
                          "trade.", "OrderSend"):
            self.assertNotIn(forbidden, AUTO_INIT)

    def test_on_tick_still_blocks_and_has_no_entry_path(self):
        self.assertIn("!runtimeEnabled || !InpStartEnabled || !InpAllowNewEntries", ON_TICK)
        for forbidden in ("GetSignal(", "PlaceEntry(", "ManagePositions(", "trade."):
            self.assertNotIn(forbidden, ON_TICK)


class TesterAutoInitGatingTests(unittest.TestCase):
    def test_tester_detection_uses_mql_tester(self):
        fn = block(EA, "bool MGX_IsStrategyTesterRun()")
        self.assertIn("MQLInfoInteger(MQL_TESTER)!=0", fn)

    def test_gate_precedes_every_state_mutation(self):
        gate = AUTO_INIT.index("if(!MGX_IsStrategyTesterRun() || MQLInfoInteger(MQL_OPTIMIZATION)!=0)")
        self.assertLess(AUTO_INIT.index("if(!InpTesterAutoInitRiskState)"), gate)
        for mutation in ("FileOpen(", "FileDelete(", "GlobalVariableSet(", "WriteRiskSnapshotUnlocked(",
                         "GlobalVariableDel("):
            self.assertLess(gate, AUTO_INIT.index(mutation), mutation)

    def test_rejection_outside_tester_is_audited_and_returns_before_any_write(self):
        gate = AUTO_INIT.index("if(!MGX_IsStrategyTesterRun() || MQLInfoInteger(MQL_OPTIMIZATION)!=0)")
        rejected = AUTO_INIT[gate:AUTO_INIT.index("return;", gate) + len("return;")]
        self.assertIn('AuditEvent("TESTER_RISK_STATE_AUTOINIT_REJECTED"', rejected)
        self.assertIn("not initialized", rejected)
        self.assertIn("new entries remain disabled", rejected)
        for mutation in ("FileOpen(", "FileDelete(", "GlobalVariableSet(", "WriteRiskSnapshotUnlocked("):
            self.assertNotIn(mutation, rejected)

    def test_namespace_guard_precedes_deletes_and_writes(self):
        guard = AUTO_INIT.index("StringFind(RiskStateFileName(),MGX_TESTER_RISK_STATE_PREFIX)!=0")
        self.assertLess(guard, AUTO_INIT.index("FileDelete("))
        for delete in re.findall(r"FileDelete\(([^;]*)\);", AUTO_INIT):
            self.assertTrue(delete.startswith("RiskStateFileName()"), delete)

    def test_single_call_site_in_on_init_directly_before_load_risk_state(self):
        self.assertEqual(EA.count("TesterAutoInitRiskState();"), 1)
        self.assertRegex(ON_INIT, r"TesterAutoInitRiskState\(\);\n\s+LoadRiskState\(\);")

    def test_failure_paths_are_audited_and_leave_entries_disabled(self):
        self.assertGreaterEqual(AUTO_INIT.count('AuditEvent("TESTER_RISK_STATE_AUTOINIT_FAILED"'), 3)
        self.assertGreaterEqual(AUTO_INIT.count("new entries remain disabled"), 4)
        self.assertIn("durableSnapshotCacheValid=false;", AUTO_INIT)


class TesterAutoInitAuditAndSchemaTests(unittest.TestCase):
    def test_success_event_is_audited_with_locks_off_and_execution_locked(self):
        success = AUTO_INIT[AUTO_INIT.index('AuditEvent("TESTER_RISK_STATE_AUTOINIT",'):]
        for token in ("daily_lock=0", "drawdown_lock=0", "execution=LOCKED", "file=%s", "equity=%s"):
            self.assertIn(token, success)

    def test_reuses_ea_v3_writer_with_no_second_serializer(self):
        self.assertIn("WriteRiskSnapshotUnlocked()", AUTO_INIT)
        for forbidden in ("FileWrite(", "CryptEncode", "RiskStateChecksum(", "MGX_RISK_STATE_V",
                          "FILE_CSV"):
            self.assertNotIn(forbidden, AUTO_INIT)

    def test_ea_writer_and_initializer_script_emit_the_same_v3_record(self):
        def payload_pieces(source, fn_marker):
            body = source[source.index(fn_marker):]
            body = body[:body.index("RiskStateChecksum(payload)")]
            return re.findall(r'"MGX_RISK_STATE_V3|\|"|DoubleToString\([^,]+,8\)|\(string\)\w+\(?[^)]*\)?',
                              body)
        def written_columns(source):
            m = re.search(r'FileWrite\(handle,"MGX_RISK_STATE_V3",(.*?)checksum\);', source, re.S)
            self.assertIsNotNone(m)
            cols = [c.strip() for c in re.split(r",\s*(?![^()]*\))", m.group(1)) if c.strip()]
            return len(cols) + 2
        self.assertEqual(written_columns(EA), written_columns(SCRIPT))
        self.assertEqual(written_columns(EA), 10)
        self.assertEqual(EA.count('"MGX_RISK_STATE_V3|"'), SCRIPT.count('"MGX_RISK_STATE_V3|"'))
        self.assertEqual(payload_pieces(EA, "bool WriteRiskSnapshotUnlocked()").count('DoubleToString'),
                         payload_pieces(SCRIPT, "void OnStart()").count('DoubleToString'))
        for fn in ("string RiskScopeHash()", "string RiskStateChecksum(const string payload)"):
            self.assertEqual(block(EA, fn), block(SCRIPT, fn))

    def test_seeded_values_come_from_tester_equity_with_locks_cleared(self):
        self.assertIn('GlobalVariableSet(StateKey("DAY_EQ"),testerEquity)', AUTO_INIT)
        self.assertIn('GlobalVariableSet(StateKey("PEAK_EQ"),testerEquity)', AUTO_INIT)
        self.assertIn("GlobalVariableSet(dailyLockKey,0.0)", AUTO_INIT)
        self.assertIn("GlobalVariableSet(drawdownLockKey,0.0)", AUTO_INIT)
        self.assertIn("testerNow<=0", AUTO_INIT)
        self.assertIn("testerEquity<=0.0", AUTO_INIT)


class TesterNamespaceIsolationTests(unittest.TestCase):
    def test_live_prefix_is_unchanged_and_tester_prefix_is_distinct(self):
        self.assertIn('#define MGX_LIVE_RISK_STATE_PREFIX   "MGX_RiskState_"', EA)
        self.assertIn('#define MGX_TESTER_RISK_STATE_PREFIX "MGX_TesterRiskState_"', EA)
        prefix = block(EA, "string RiskStatePrefix()")
        self.assertIn("MGX_IsStrategyTesterRun() ? MGX_TESTER_RISK_STATE_PREFIX : MGX_LIVE_RISK_STATE_PREFIX", prefix)

    def test_file_and_lock_names_use_the_prefix_helper_only(self):
        self.assertIn('RiskStatePrefix()+(string)AccountInfoInteger(ACCOUNT_LOGIN)', block(EA, "string RiskStateFileName()"))
        self.assertIn('".csv"', block(EA, "string RiskStateFileName()"))
        self.assertIn('".lock"', block(EA, "string RiskStateLockName()"))
        self.assertNotIn('"MGX_RiskState_"+', EA)
        self.assertNotIn('"MGX_TesterRiskState_"+', EA)

    def test_fail_closed_reload_is_still_in_place(self):
        refresh = block(EA, "void RefreshRiskState()")
        self.assertIn("if(!LoadOrMigrateRiskSnapshot())", refresh)
        self.assertIn("dailyStateHealthy=false;", refresh)
        self.assertIn("DURABLE_RISK_STATE_RELOAD_FAILED", refresh)
        load = block(EA, "void LoadRiskState()")
        self.assertIn("!LoadOrMigrateRiskSnapshot()", load)
        self.assertIn("DURABLE_RISK_STATE_UNAVAILABLE", load)


class TesterPresetAndTrackerTests(unittest.TestCase):
    def setUp(self):
        raw = PRESET.read_bytes()
        self.assertEqual(raw[:2], b"\xff\xfe")
        self.preset = raw.decode("utf-16")
        self.values = dict(
            line.split("=", 1) for line in self.preset.splitlines()
            if line.strip() and not line.startswith(";")
        )

    def test_preset_keeps_locks_false_and_enables_only_tester_auto_init(self):
        self.assertEqual(self.values["InpStartEnabled"], "false")
        self.assertEqual(self.values["InpAllowNewEntries"], "false")
        self.assertEqual(self.values["InpAccountProfile"], "0")
        self.assertEqual(self.values["InpTesterAutoInitRiskState"], "true")
        self.assertEqual(sorted(self.values), sorted([
            "InpAccountProfile", "InpStartEnabled", "InpAllowNewEntries",
            "InpEnableAuditLog", "InpTesterAutoInitRiskState"]))
        for name in self.values:
            self.assertIn(name, EA)

    def test_tracker_records_pr256_benchmark_and_keeps_g3_not_run(self):
        for token in ("0:01:53.061", "0:05:11.893", "1,065,820", "3,657,340", "6,874",
                      "27,496", "49140629763", "#256"):
            self.assertIn(token, TRACKER)
        self.assertIn("| G3 — Strategy Tester | NOT RUN", TRACKER)
        self.assertIn("**Demo readiness: 3.5/7 = 50.0%**", TRACKER)
        self.assertNotRegex(TRACKER, r"G3 — Strategy Tester \| \*\*PASS")


if __name__ == "__main__":
    unittest.main()
