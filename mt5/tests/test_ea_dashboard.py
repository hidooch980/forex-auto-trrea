"""Source-contract tests for the on-chart MGX dashboard in MGX_Risk_Manager.mq5.

The dashboard is display plus guarded controls only. These tests pin the
safety invariants that cannot be exercised without a live MT5 chart.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EA = (REPO / "mt5" / "Experts" / "MGX_Risk_Manager.mq5").read_text(encoding="utf-8")

START_MARK = "#define MGX_DB_PREFIX"
END_MARK = "string MGXAccountMarginModeText()"
DB = EA[EA.index(START_MARK):EA.index(END_MARK)]


def body(source: str, signature: str) -> str:
    start = source.index(signature)
    depth = 0
    opened = False
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
            opened = True
        elif char == "}":
            depth -= 1
            if opened and depth == 0:
                return source[start:index + 1]
    raise AssertionError(signature)


class EaDashboardSourceContract(unittest.TestCase):
    def test_show_dashboard_input_exists_with_group_and_default_true(self):
        self.assertIn('input group "09 - Dashboard"', EA)
        self.assertRegex(EA, r"input bool\s+InpShowDashboard=true;")
        self.assertRegex(EA, r"input ENUM_BASE_CORNER\s+InpDashboardCorner=CORNER_LEFT_UPPER;")

    def test_dashboard_is_single_ex5_no_extra_include(self):
        self.assertEqual(len(re.findall(r"^#include", EA, re.M)), 2)
        self.assertFalse((REPO / "mt5" / "Include" / "MGX_Dashboard.mqh").exists())

    def test_disabled_in_non_visual_tester_and_optimization(self):
        allowed = body(EA, "bool MGXDashboardAllowed()")
        self.assertIn("!InpShowDashboard", allowed)
        self.assertIn("MQLInfoInteger(MQL_OPTIMIZATION)!=0", allowed)
        self.assertIn("MQLInfoInteger(MQL_TESTER)!=0 && MQLInfoInteger(MQL_VISUAL_MODE)==0", allowed)
        init = body(EA, "int OnInit()")
        self.assertIn("mgxDbActive=MGXDashboardAllowed();", init)
        self.assertIn("if(mgxDbActive)", init)
        self.assertEqual(EA.count("MGXDashboardInit();"), 1)

    def test_every_dashboard_entry_point_is_inert_when_inactive(self):
        self.assertIn("if(!mgxDbActive)", body(EA, "void MGXDashboardRefresh("))
        self.assertIn("if(!mgxDbActive)", body(EA, "bool MGXDashboardHandleChartEvent("))
        update_panel = body(EA, "void UpdatePanel()")
        self.assertIn("if(mgxDbActive)", update_panel)
        self.assertLess(update_panel.index("if(mgxDbActive)"), update_panel.index("Comment(pageText)"))

    def test_objects_use_prefix_and_are_cleaned_in_ondeinit(self):
        self.assertIn('#define MGX_DB_PREFIX      "MGX_DB_"', EA)
        destroy = body(EA, "void MGXDashboardDestroy()")
        self.assertIn("ObjectsDeleteAll(0,MGX_DB_PREFIX)", destroy)
        self.assertIn("EventKillTimer()", destroy)
        self.assertIn("MGXDashboardDestroy();", body(EA, "void OnDeinit("))
        # Every dashboard object is created through a prefixed name.
        self.assertEqual(DB.count("ObjectCreate("), 3)
        for fn in ("MGXDbRect", "MGXDbLabel", "MGXDbButton"):
            self.assertIn("MGX_DB_PREFIX+part", body(DB, "void %s(" % fn))

    def test_execution_locks_and_defaults_unchanged(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("input bool               InpStartEnabled=false;", EA)
        self.assertIn("input bool               InpAllowNewEntries=false;", EA)
        self.assertIn("bool runtimeEnabled=false;", EA)
        self.assertIn(
            "runtimeEnabled=MGX_EXECUTION_BUILD_ENABLED && InpStartEnabled && InpAllowNewEntries &&", EA)
        self.assertIn("if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", EA)
        init = body(EA, "int OnInit()")
        hedging = init[init.index("marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING"):]
        self.assertIn("return(INIT_FAILED)", hedging[:400])
        self.assertIn("fail-safe: all charts start paused", EA)
        self.assertNotIn("#define MGX_EXECUTION_BUILD_ENABLED true", EA)

    def test_dashboard_never_assigns_locks_or_clears_paused(self):
        for forbidden in (
            "MGX_EXECUTION_BUILD_ENABLED=", "InpStartEnabled=", "InpAllowNewEntries=",
            "runtimeEnabled=true", "runtimeEnabled=!", "stateHealthy=true", "dailyStateHealthy=true",
            "dailyLock=false", "equityDrawdownLock=false",
            "GlobalVariableSet(pauseKey,0", "GlobalVariableDel(pauseKey", "GlobalVariableSet(dailyLockKey",
            "GlobalVariableSet(drawdownLockKey", "GlobalVariableDel(",
        ):
            self.assertNotIn(forbidden, DB, forbidden)
        for call in re.findall(r"GlobalVariableSet\(([^,]+),", DB):
            self.assertEqual(call.strip(), "pauseKey")
        for value in re.findall(r"GlobalVariableSet\(pauseKey,([^)]*)\)", DB):
            self.assertEqual(value, "1.0")

    def test_pause_is_always_allowed_and_only_moves_toward_safe(self):
        pause = body(EA, "void MGXDashboardPauseEntries()")
        self.assertIn("runtimeEnabled=false;", pause)
        self.assertIn("GlobalVariableSet(pauseKey,1.0)", pause)
        self.assertIn("DASHBOARD_PAUSE_ENTRIES", pause)
        self.assertNotIn("MGX_EXECUTION_BUILD_ENABLED", pause)

    def test_resume_and_close_buttons_are_gated_and_refuse_with_audit(self):
        locked = body(EA, "bool MGXDashboardActionsLocked()")
        for gate in ("!MGX_EXECUTION_BUILD_ENABLED", "!InpStartEnabled", "!InpAllowNewEntries",
                     "!runtimeEnabled", "!accountProfileAllowsValidation", "!stateHealthy",
                     "!dailyStateHealthy", "dailyLock", "equityDrawdownLock", "GlobalVariableGet(pauseKey)>0.5"):
            self.assertIn(gate, locked)
        refuse = body(EA, "void MGXDashboardRefuseAction(")
        self.assertIn('AuditEvent("DASHBOARD_ACTION_REFUSED_LOCKED"', refuse)
        self.assertIn("MGXDashboardLockReason()", refuse)
        self.assertNotIn("GlobalVariableSet", refuse)
        handler = body(EA, "bool MGXDashboardHandleChartEvent(")
        for button, action in (("B_RESUME", "RESUME_ENTRIES"), ("B_CALL", "CLOSE_ALL"),
                               ("B_CWIN", "CLOSE_WINNERS"), ("B_CLOS", "CLOSE_LOSERS")):
            self.assertRegex(
                handler,
                r'MGX_DB_PREFIX\+"%s"\)\s+MGXDashboardRefuseAction\("%s"\);' % (button, action))
        self.assertIn('MGX_DB_PREFIX+"B_PAUSE")\n      MGXDashboardPauseEntries();', handler)

    def test_locked_buttons_are_visibly_greyed_with_locked_label(self):
        refresh = body(EA, "void MGXDashboardRefresh(")
        self.assertIn('string lockTag=locked ? "[LOCKED]" : "[NO ORDER PATH]";', refresh)
        for part in ("B_RESUME", "B_CALL", "B_CWIN", "B_CLOS"):
            self.assertRegex(
                refresh,
                r'MGXDbSetButton\("%s",.*lockTag,MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T\);' % part)
        self.assertIn("RESUME ENTRIES [LOCKED]", DB)
        self.assertIn("CLOSE ALL [LOCKED]", DB)
        self.assertIn("DEMO-ONLY | EXECUTION LOCKED", DB)

    def test_no_order_path_reachable_from_dashboard(self):
        for forbidden in (
            "OrderSend", "OrderSendAsync", "CTrade", "trade.", "PositionClose", "PositionModify",
            "OrderDelete", "PlaceEntry", "ManagePositions", "mgxOrderLifecycle", "TRADE_ACTION_",
            "CloseAll", "ClosePosition",
        ):
            self.assertNotIn(forbidden, DB, forbidden)
        # The only trade-API mutations in the whole EA keep their pre-dashboard counts.
        self.assertEqual(EA.count("trade.Buy("), 1)
        self.assertEqual(EA.count("trade.Sell("), 1)
        self.assertEqual(EA.count("trade.PositionModify("), 1)
        self.assertEqual(EA.count("trade.OrderDelete("), 1)
        self.assertEqual(EA.count("trade.PositionClose("), 0)
        self.assertNotIn("OrderSend(", EA)

    def test_refresh_is_throttled_and_has_timer(self):
        self.assertRegex(DB, r"#define MGX_DB_REFRESH_MS\s+(\d+)")
        interval = int(re.search(r"#define MGX_DB_REFRESH_MS\s+(\d+)", DB).group(1))
        self.assertGreaterEqual(interval, 500)
        self.assertLessEqual(interval, 1000)
        refresh = body(EA, "void MGXDashboardRefresh(")
        self.assertIn("GetTickCount()", refresh)
        self.assertIn("<(uint)MGX_DB_REFRESH_MS", refresh)
        self.assertIn("EventSetMillisecondTimer(", body(EA, "void MGXDashboardInit()"))
        self.assertIn("MGXDashboardRefresh(false);", body(EA, "void OnTimer()"))
        self.assertIn("MGXDashboardRefresh(false);", body(EA, "void UpdatePanel()"))

    def test_no_per_tick_object_recreation(self):
        refresh = body(EA, "void MGXDashboardRefresh(")
        for forbidden in ("ObjectCreate(", "ObjectDelete(", "ObjectsDeleteAll(", "MGXDashboardBuild("):
            self.assertNotIn(forbidden, refresh)
        build_callers = [m.start() for m in re.finditer(r"MGXDashboardBuild\(\);", EA)]
        # Init, chart-resize (non-left corners only), minimize toggle, dock toggle.
        self.assertEqual(len(build_callers), 4)
        self.assertIn("MGXDbCacheChanged(", body(EA, "void MGXDbSetText("))

    def test_never_fabricates_values(self):
        refresh = body(EA, "void MGXDashboardRefresh(")
        self.assertGreaterEqual(refresh.count('"N/A'), 6)
        self.assertIn("MathIsValidNumber", DB)
        self.assertIn("dayStartEquity>0.0", refresh)
        self.assertIn("equityPeak>0.0", refresh)
        self.assertIn("N/A (no margin in use)", refresh)
        self.assertIn("N/A (no valid quote)", refresh)

    def test_shows_required_sections_and_fields(self):
        for token in (
            "ACCOUNT & PROFILE", "RISK & DRAWDOWN", "SAFETY LOCKS & FILTERS", "QUICK CONTROLS",
            "Active profile", "Hedging account", "Account / server", "Live spread", "Margin level",
            "Balance", "Equity", "Floating P/L", "Daily drawdown / limit", "Total drawdown / limit",
            "Daily risk budget left", "Durable risk state",
            "MGX_EXECUTION_BUILD_ENABLED", "InpStartEnabled", "InpAllowNewEntries",
            "PAUSED (fail-closed)", "Session filter", "Spread filter", "Open positions (own)",
            "UNAVAILABLE (fail-closed)", "OK (TESTER AUTO-INIT)",
            "PAUSE NEW ENTRIES", "CLOSE WIN", "CLOSE LOSS",
        ):
            self.assertIn(token, DB, token)

    def test_dark_theme_palette(self):
        self.assertIn("MGX_DB_C_BG        C'7,11,20'", DB)
        self.assertIn("MGX_DB_C_PANEL     C'13,19,34'", DB)
        self.assertIn("MGX_DB_C_CYAN      C'0,229,255'", DB)
        self.assertIn("MGX_DB_C_GREEN     C'0,230,118'", DB)
        self.assertIn("MGX_DB_C_RED       C'255,82,82'", DB)

    def test_onchartevent_dispatches_dashboard_first_and_keeps_legacy_pause(self):
        event = EA[EA.index("void OnChartEvent("):]
        self.assertTrue(event.split("{", 1)[1].lstrip().startswith(
            "if(MGXDashboardHandleChartEvent(id,sparam))"))
        self.assertIn("MGX_CHART_ACTION_BLOCKED", event)
        self.assertIn("GlobalVariableSet(pauseKey,1.0)", event)

    def test_legacy_panel_only_when_dashboard_inactive(self):
        init = body(EA, "int OnInit()")
        self.assertRegex(
            init,
            r"if\(mgxDbActive\)\s+MGXDashboardInit\(\);\s+else\s+\{\s+CreateButton\(buttonToggle")


if __name__ == "__main__":
    unittest.main()
