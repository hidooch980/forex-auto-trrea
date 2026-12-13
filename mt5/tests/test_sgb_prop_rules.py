"""Source-contract tests for the SGB prop-rule overlay and device ID in MGX_Risk_Manager.mq5."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EA = (ROOT / "mt5" / "Experts" / "MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
SGB = EA[EA.index("//| Device identity (non-secret, NOT a hardware ID)."):EA.index("#define MGX_DB_PREFIX")]
SGB_CODE = "\n".join(line.split("//", 1)[0] for line in SGB.splitlines())
DOC = (ROOT / "mt5" / "docs" / "PROP_SGB_RULES.md").read_text(encoding="utf-8")


def body(signature: str) -> str:
    start = EA.index(signature)
    depth, opened = 0, False
    for index in range(start, len(EA)):
        if EA[index] == "{":
            depth += 1
            opened = True
        elif EA[index] == "}":
            depth -= 1
            if opened and depth == 0:
                return EA[start:index + 1]
    raise AssertionError(signature)


def num(name: str) -> float:
    return float(re.search(r"input\s+\w+\s+%s=([0-9.]+);" % name, EA).group(1))


class SgbEaSourceContract(unittest.TestCase):
    def test_defaults(self):
        self.assertIn("input ENUM_MGX_PROP_RULESET InpPropRuleSet=MGX_PROP_NONE;", EA)
        self.assertRegex(EA, r"input double\s+InpPropInitialBalance=0\.0;")
        self.assertRegex(EA, r'input string\s+InpExpectedDeviceId="";')
        self.assertEqual(num("InpSgbDailyStopPercent"), 4.0)
        self.assertEqual(num("InpSgbTotalStopPercent"), 10.0)
        self.assertEqual(num("InpSgbOpenRiskCapPercent"), 2.5)
        self.assertEqual(num("InpSgbOpenRiskCapLargePercent"), 1.7)

    def test_buffers_at_or_below_hard_limits(self):
        hard = {k: float(v) for k, v in re.findall(r"#define (MGX_SGB_\w+)\s+([0-9.]+)", EA)}
        self.assertEqual(hard["MGX_SGB_DAILY_HARD_PCT"], 5.0)
        self.assertEqual(hard["MGX_SGB_TOTAL_HARD_PCT"], 12.0)
        self.assertEqual(hard["MGX_SGB_RISK_HARD_PCT"], 3.0)
        self.assertEqual(hard["MGX_SGB_RISK_HARD_LARGE"], 2.0)
        self.assertEqual(hard["MGX_SGB_RISK_HARD_PENALTY"], 1.0)
        self.assertLess(num("InpSgbDailyStopPercent"), hard["MGX_SGB_DAILY_HARD_PCT"])
        self.assertLess(num("InpSgbTotalStopPercent"), hard["MGX_SGB_TOTAL_HARD_PCT"])
        self.assertLess(num("InpSgbOpenRiskCapPercent"), hard["MGX_SGB_RISK_HARD_PCT"])
        self.assertLess(num("InpSgbOpenRiskCapLargePercent"), hard["MGX_SGB_RISK_HARD_LARGE"])
        self.assertLess(num("InpSgbOpenRiskCapPenaltyPercent"), hard["MGX_SGB_RISK_HARD_PENALTY"])
        init = body("int OnInit()")
        for token in ("InpSgbDailyStopPercent>MGX_SGB_DAILY_HARD_PCT",
                      "InpSgbTotalStopPercent>MGX_SGB_TOTAL_HARD_PCT",
                      "InpSgbOpenRiskCapPercent>MGX_SGB_RISK_HARD_PCT",
                      "InpSgbOpenRiskCapLargePercent>MGX_SGB_RISK_HARD_LARGE",
                      "InpSgbOpenRiskCapPenaltyPercent>MGX_SGB_RISK_HARD_PENALTY",
                      "!MGXSgbSizeValid(InpPropInitialBalance)"):
            self.assertIn(token, init)
        self.assertIn("return(INIT_PARAMETERS_INCORRECT)", init)
        self.assertIn("MathMin(cap,MGXSgbHardOpenRiskPct())", body("double MGXSgbOpenRiskCapPct()"))

    def test_execution_locks_unchanged(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertRegex(EA, r"input bool\s+InpStartEnabled=false;")
        self.assertRegex(EA, r"input bool\s+InpAllowNewEntries=false;")
        self.assertIn("if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", EA)
        self.assertIn("runtimeEnabled=MGX_EXECUTION_BUILD_ENABLED && InpStartEnabled && InpAllowNewEntries &&", EA)

    def test_sgb_code_never_enables_anything(self):
        for forbidden in ("runtimeEnabled=true", "stateHealthy=true", "dailyStateHealthy=true",
                          "accountProfileAllowsValidation", "dailyLock=false", "equityDrawdownLock=false",
                          "GlobalVariableSet(pauseKey,0", "GlobalVariableDel(", "InpStartEnabled=",
                          "InpAllowNewEntries=", "OrderSend", "trade.", "CTrade", "PositionClose"):
            self.assertNotIn(forbidden, SGB_CODE, forbidden)
        for value in re.findall(r"GlobalVariableSet\(([^)]*)\)", SGB):
            self.assertEqual(value.replace(" ", ""), "pauseKey,1.0")
        for value in re.findall(r"runtimeEnabled=([^;]+);", SGB):
            self.assertEqual(value, "false")

    def test_prop_profiles_still_blocked(self):
        limits = body("bool MGX_ProfileLimits(")
        for profile in ("MGX_PROFILE_PROP_CHALLENGE", "MGX_PROFILE_PROP_FUNDED", "MGX_PROFILE_PERSONAL_REAL"):
            case = limits[limits.index("case %s:" % profile):]
            self.assertTrue(case.split(":", 1)[1].strip().startswith("eligible=false"))
        self.assertIn("else if(InpAccountProfile!=MGX_PROFILE_DEMO)", EA)

    def test_sgb_always_blocks_entries_and_is_wired_into_gates(self):
        self.assertIn("if(!mgxSgbActive)\n      return(false);\n   return(true);", body("bool MGXSgbBlocksEntries()"))
        tick = body("void OnTick()")
        self.assertIn("MGXSgbEvaluate();", tick)
        self.assertIn("mgxDeviceIdMismatch || MGXSgbBlocksEntries())\n      return;", tick)
        entry = body("bool PlaceEntryUnderLock(")
        self.assertLess(entry.index("if(!MGX_EXECUTION_BUILD_ENABLED)"),
                        entry.index("if(mgxDeviceIdMismatch || MGXSgbBlocksEntries())"))
        self.assertIn("MGXSgbInit();", body("int OnInit()"))
        self.assertIn("mgxSgbActive=(InpPropRuleSet!=MGX_PROP_NONE);", SGB)

    def test_audit_events(self):
        for event in ("SGB_DAILY_BUFFER_HIT", "SGB_TOTAL_BUFFER_HIT", "SGB_OPEN_RISK_CAP_HIT",
                      "SGB_TARGET_REACHED_LOCK", "SGB_CRYPTO_WEEKEND_BLOCK", "SGB_PHASE_DEADLINE_EXPIRED",
                      "SGB_WEEKEND_HOLD_WARNING", "SGB_AUTOMATED_ENTRY_PROHIBITED", "SGB_RULESET_ACTIVE",
                      "SGB_DAILY_HARD_LIMIT_TOUCHED", "SGB_TOTAL_HARD_LIMIT_TOUCHED",
                      "DEVICE_ID", "DEVICE_ID_MISMATCH", "PROP_OR_DEVICE_ENTRY_BLOCK"):
            self.assertIn('"%s"' % event, EA, event)

    def test_rule_numbers_in_ea(self):
        self.assertIn("return(InpSgbPhase==MGX_SGB_PHASE_1 ? 8.0 : 4.0);", SGB)
        self.assertIn("return(InpSgbPhase==MGX_SGB_PHASE_1 ? 10.0 : 5.0);", SGB)
        days = body("int MGXSgbDeadlineDays()")
        self.assertIn("return(30);", days)
        self.assertIn("return(60);", days)
        self.assertIn("{1000.0,2500.0,5000.0,10000.0,25000.0,50000.0,100000.0,200000.0}", SGB)
        self.assertIn("InpPropInitialBalance>=100000.0 ? MGX_SGB_RISK_HARD_LARGE : MGX_SGB_RISK_HARD_PCT", SGB)
        self.assertIn("InpSgbAbusePenaltyActive && InpPropInitialBalance>=50000.0", SGB)

    def test_day_start_balance_from_server_midnight_history(self):
        fn = body("bool MGXSgbDayStartBalance(")
        for token in ("HistorySelect(midnight", "DEAL_PROFIT", "DEAL_SWAP", "DEAL_COMMISSION", "DEAL_FEE",
                      "ACCOUNT_BALANCE"):
            self.assertIn(token, fn)
        self.assertIn("TimeTradeServer()", body("datetime MGXSgbServerNow()"))

    def test_daily_and_total_use_min_of_balance_and_equity(self):
        fn = body("void MGXSgbEvaluate()")
        self.assertIn("double lowest=MathMin(balance,equity);", fn)
        self.assertIn("lowest<=dailyBuffer", fn)
        self.assertIn("lowest<=totalBuffer", fn)
        self.assertIn("(balance-equity)/balance*100.0", fn)

    def test_device_id(self):
        fn = body("string MGXComputeDeviceId()")
        for token in ("TERMINAL_DATA_PATH", "TERMINAL_COMMONDATA_PATH", "TERMINAL_COMPANY",
                      "CRYPT_HASH_SHA256", "i<6"):
            self.assertIn(token, fn)
        init = body("void MGXDeviceIdInit()")
        self.assertIn('AuditEvent("DEVICE_ID"', init)
        self.assertIn("ACCOUNT_LOGIN", init)
        self.assertIn("ACCOUNT_SERVER", init)
        self.assertIn("not a hardware id", init)
        status = body("string MGXDeviceIdStatus()")
        for token in ('"NOT SET"', '"MISMATCH"', '"MATCH"'):
            self.assertIn(token, status)
        self.assertIn("MGXDeviceIdInit();", body("int OnInit()"))

    def test_dashboard_section_gated(self):
        paint = body("void MGXDbPaint()")
        self.assertIn("mgxDbTab==MGX_DB_TAB_PROP && mgxDbPropVisible", paint)
        tabs = body("void MGXDbPaintTabs(")
        self.assertIn("if(t==MGX_DB_TAB_PROP && !mgxDbPropVisible)", tabs)
        collect = body("void MGXDbCollect()")
        self.assertIn("mgxDbPropVisible=(InpPropRuleSet!=MGX_PROP_NONE);", collect)
        self.assertIn("if(mgxDbPropVisible)\n      MGXDashboardRefreshSgb(balance,equity);", collect)
        prop = body("void MGXDbPaintProp(")
        for key in ("SGB_PLAN", "SGB_INIT", "SGB_DAY", "SGB_TOT", "SGB_RISK", "SGB_TGT", "SGB_DAYS",
                    "SGB_WKND", "SGB_AUTO", "SGB_TITLE"):
            self.assertIn("MGX_S_%s" % key, prop)
        self.assertIn('"PROP RULES - SGB (SARMAYEGOZAR BARTAR)"', EA)
        device = body("void MGXDbPaintDevice(")
        self.assertIn("MGX_S_DEVICE_ID", device)
        self.assertIn("MGX_S_DEVICE_CHECK", device)
        sgb_refresh = body("void MGXDashboardRefreshSgb(")
        self.assertIn("mgxDbPropVal[i]=MGXDbT(MGX_S_NA);", sgb_refresh)
        self.assertIn("mgxDbPropVal[8]=MGXDbT(MGX_S_SGB_PROHIBITED);", sgb_refresh)
        self.assertIn('"PROHIBITED BY SGB"', EA)

    def test_presets_keep_locks_off(self):
        for name in ("MGX_SGB_PlanB_10k.set", "MGX_SGB_PlanA_10k.set"):
            text = (ROOT / "mt5" / "presets" / name).read_bytes().decode("utf-16")
            self.assertIn("InpStartEnabled=false", text)
            self.assertIn("InpAllowNewEntries=false", text)
            self.assertIn("InpAccountProfile=0", text)
            self.assertIn("InpPropInitialBalance=10000", text)

    def test_doc_cites_official_source_and_open_questions(self):
        self.assertIn("https://sarmayegozarebartar.com/select-the-rules/", DOC)
        self.assertIn("automated EAs are NOT allowed", DOC)
        self.assertIn("ask SGB support by ticket", DOC)
        self.assertIn("no hardware-ID API", DOC)
        self.assertIn("VPS", DOC)


if __name__ == "__main__":
    unittest.main()
