"""Source-contract tests for the on-chart MGX dashboard (v2, CCanvas) in MGX_Risk_Manager.mq5.

The dashboard is display plus guarded controls only. These tests pin the
safety invariants that cannot be exercised without a live MT5 chart.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EA = (REPO / "mt5" / "Experts" / "MGX_Risk_Manager.mq5").read_text(encoding="utf-8")

VIEW = EA[EA.index("//@@MGX_DB_VIEW_BEGIN"):EA.index("//@@MGX_DB_VIEW_END")]
CTRL = EA[EA.index("#define MGX_DB_PREFIX"):EA.index("string MGXAccountMarginModeText()")]
DB = VIEW + CTRL
DEMO = EA[EA.index("//@@MGX_DEMO_CLOSE_BEGIN"):EA.index("//@@MGX_DEMO_CLOSE_END")]
EN_TABLE = EA[EA.index("string mgxDbStrEn[MGX_S_COUNT]="):EA.index("string mgxDbStrFa[MGX_S_COUNT]=")]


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
    def test_dashboard_inputs_exist_with_group_and_defaults(self):
        self.assertIn('input group "09 - Dashboard"', EA)
        self.assertRegex(EA, r"input bool\s+InpShowDashboard=true;")
        self.assertRegex(EA, r"input ENUM_BASE_CORNER\s+InpDashboardCorner=CORNER_LEFT_UPPER;")
        self.assertRegex(EA, r"input ENUM_MGX_DB_LANG\s+InpDashboardLanguage=MGX_DB_LANG_FA;")
        self.assertRegex(EA, r"input bool\s+InpDashboardPersianDigits=true;")
        self.assertRegex(EA, r"input ENUM_MGX_DB_RTL\s+InpDashboardRtlMode=MGX_DB_RTL_REVERSE;")
        self.assertRegex(EA, r'input string\s+InpDashboardFontFa="Vazirmatn Medium";')
        self.assertRegex(EA, r'input string\s+InpDashboardFontFaBold="Vazirmatn SemiBold";')
        self.assertRegex(EA, r"input double\s+InpDashboardScale=0\.0;")

    def test_font_fallback_and_dpi_scale(self):
        self.assertIn("MGXDbResolveFonts();", body(EA, "void MGXDashboardInit()"))
        fonts = body(EA, "void MGXDbResolveFonts()")
        self.assertIn('MGXDbResolveFont(InpDashboardFontFa,"Vazirmatn","Tahoma")', fonts)
        self.assertIn("InpDashboardFontFaBold", fonts)
        self.assertIn("mgxDbFaStrongFlag=true;", fonts)  # Vazirmatn Bold / Tahoma Bold fallback
        installed = body(EA, "bool MGXDbFontInstalled(")
        self.assertIn("TextSetFont(", installed)
        self.assertIn("TextGetSize(", installed)
        scale = body(EA, "double MGXDbComputeScale()")
        self.assertIn("TERMINAL_SCREEN_DPI", scale)
        self.assertIn("MathMax(0.75,MathMin(2.5,s))", scale)
        handler = body(EA, "bool MGXDashboardHandleChartEvent(")
        self.assertIn("/mgxDbScale", handler)
        self.assertIn("CreateBitmapLabel(0,0,MGX_DB_CANVAS,mgxDbOriginX,mgxDbOriginY,mgxDbPxW,mgxDbPxH,", EA)
        # Vazirmatn is installed on the PC, never shipped inside the EA.
        self.assertNotIn("https://", EA)

    def test_dashboard_is_single_ex5_only_standard_canvas_include(self):
        includes = re.findall(r"^#include\s+(\S+)", EA, re.M)
        self.assertEqual(includes, ["<Trade/Trade.mqh>", "<Canvas\\Canvas.mqh>", '"MGX_Order_Lifecycle.mqh"'])
        self.assertFalse((REPO / "mt5" / "Include" / "MGX_Dashboard.mqh").exists())

    def test_source_stays_ascii(self):
        # Persian UI text is stored as \xhhhh escapes so MetaEditor's source encoding cannot garble it.
        self.assertTrue(all(ord(ch) < 128 for ch in EA))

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

    def test_single_prefixed_canvas_object_cleaned_in_ondeinit(self):
        self.assertIn('#define MGX_DB_PREFIX      "MGX_DB_"', EA)
        self.assertIn('#define MGX_DB_CANVAS      "MGX_DB_CANVAS"', EA)
        self.assertNotIn("ObjectCreate(", DB)
        self.assertEqual(DB.count("CreateBitmapLabel("), 1)
        self.assertIn("mgxDbCanvas.CreateBitmapLabel(0,0,MGX_DB_CANVAS,", body(EA, "void MGXDashboardBuild()"))
        destroy = body(EA, "void MGXDashboardDestroy()")
        self.assertIn("ObjectsDeleteAll(0,MGX_DB_PREFIX)", destroy)
        self.assertIn("mgxDbCanvas.Destroy()", destroy)
        self.assertIn("EventKillTimer()", destroy)
        self.assertIn("ChartSetInteger(0,CHART_EVENT_MOUSE_MOVE,mgxDbMouseMovePrev)", destroy)
        self.assertIn("MGXDashboardDestroy();", body(EA, "void OnDeinit("))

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
            "GlobalVariableSet(drawdownLockKey", "GlobalVariableDel(", "GlobalVariableSetOnCondition(",
        ):
            self.assertNotIn(forbidden, DB, forbidden)
        # Only the pause flag (towards PAUSED) and UI-only keys may be written.
        for call in re.findall(r"GlobalVariableSet\(([^,]+\)?),", DB):
            target = call.strip()
            self.assertTrue(target == "pauseKey" or target.startswith("MGXDbUiKey("), target)
        for value in re.findall(r"GlobalVariableSet\(pauseKey,([^)]*)\)", DB):
            self.assertEqual(value, "1.0")
        self.assertIn('#define MGX_DB_UI_PREFIX   "MGX_DBUI_"', EA)
        self.assertIn("return(MGX_DB_UI_PREFIX+", body(EA, "string MGXDbUiKey("))
        self.assertIn('string gvPrefix="MGX_EA_";', EA)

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
        # RESUME stays locked everywhere.
        self.assertRegex(handler, r'hit=="B_RESUME"\)\s+MGXDashboardRefuseAction\("RESUME_ENTRIES"\);')
        # Close buttons go to the DEMO-gated two-step path; off DEMO it refuses exactly as before.
        for button, kind in (("B_CALL", 1), ("B_CWIN", 2), ("B_CLOS", 3)):
            self.assertRegex(handler, r'hit=="%s"\)\s+MGXDashboardCloseClick\(%d\);' % (button, kind))
        self.assertRegex(handler, r'hit=="B_CONFIRM"\)\s+MGXDashboardCloseConfirm\(\);')
        self.assertIn('hit=="B_PAUSE")\n      MGXDashboardPauseEntries();', handler)
        # Every hit region the view registers is handled by the dispatcher above.
        keys = set(re.findall(r'MGXDbHit\("([A-Z_]+)"', VIEW)) | set(re.findall(r'"(B_[A-Z]+)"', VIEW))
        self.assertEqual(keys, {"H_MIN", "H_LANG", "TAB_", "B_PAUSE", "B_RESUME", "B_CALL", "B_CWIN", "B_CLOS", "B_CONFIRM"})

    def test_locked_buttons_are_visibly_greyed_with_locked_label(self):
        controls = body(EA, "void MGXDbPaintControls(")
        self.assertIn("MGX_S_LOCKED_TAG", controls)
        self.assertEqual(controls.count("MGX_DB_C_BTN_OFF_T"), 2)
        self.assertIn("MGXDbRound(x,y+48,cw,52,8,MGX_DB_C_BTN_OFF);", controls)
        for token in ('"[LOCKED]"', '"RESUME ENTRIES"', '"CLOSE ALL"', '"CLOSE WIN"', '"CLOSE LOSS"',
                      '"DEMO-ONLY | EXECUTION LOCKED"', '"PAUSE NEW ENTRIES"'):
            self.assertIn(token, EN_TABLE, token)
        self.assertIn("mgxDbLockedNow=MGXDashboardActionsLocked();", body(EA, "void MGXDbCollect()"))

    def test_no_order_path_reachable_from_dashboard(self):
        for forbidden in (
            "OrderSend", "OrderSendAsync", "CTrade", "trade.", "PositionClose", "PositionModify",
            "OrderDelete", "PlaceEntry", "ManagePositions", "mgxOrderLifecycle", "TRADE_ACTION_",
            "CloseAll", "ClosePosition",
        ):
            self.assertNotIn(forbidden, DB, forbidden)
        self.assertEqual(EA.count("trade.Buy("), 1)
        self.assertEqual(EA.count("trade.Sell("), 1)
        self.assertEqual(EA.count("trade.PositionModify("), 1)
        self.assertEqual(EA.count("trade.OrderDelete("), 1)
        self.assertEqual(EA.count("trade.PositionClose("), 0)
        self.assertNotIn("OrderSend(", EA)
        # The only close call in the EA is the DEMO-gated, reduce-only one.
        self.assertEqual(EA.count("PositionClose("), 1)
        self.assertEqual(DEMO.count("mgxDemoCloser.PositionClose(tickets[i])"), 1)

    def test_demo_close_path_is_gated_two_step_and_audited(self):
        allowed = body(EA, "bool MGXDemoCloseAllowed()")
        for gate in ("mode==ACCOUNT_TRADE_MODE_DEMO", "InpAccountProfile==MGX_PROFILE_DEMO",
                     "accountProfileAllowsValidation", "ACCOUNT_MARGIN_MODE_RETAIL_HEDGING",
                     "MQL_OPTIMIZATION", "GetLastError()!=0"):
            self.assertIn(gate, allowed)
        click = body(EA, "void MGXDashboardCloseClick(")
        self.assertLess(click.index("!MGXDemoCloseAllowed()"), click.index("MGXDashboardRefuseAction(action)"))
        self.assertLess(click.index("MGXDashboardRefuseAction(action)"), click.index("DASHBOARD_CLOSE_REQUESTED"))
        self.assertNotIn("MGXDemoCloseExecute", click)
        confirm = body(EA, "void MGXDashboardCloseConfirm()")
        self.assertIn("leftMs<=0", confirm)
        self.assertLess(confirm.index("!MGXDemoCloseAllowed()"), confirm.index("DASHBOARD_CLOSE_CONFIRMED"))
        self.assertLess(confirm.index("DASHBOARD_CLOSE_CONFIRMED"), confirm.index("MGXDemoCloseExecute(kind)"))
        self.assertIn("#define MGX_DEMO_CLOSE_CONFIRM_MS 5000", DEMO)
        execute = body(EA, "void MGXDemoCloseExecute(")
        self.assertLess(execute.index("if(!MGXDemoCloseAllowed())"), execute.index("PositionClose("))
        self.assertIn("DASHBOARD_CLOSE_RESULT", execute)
        # Reduce-only: closes by ticket, no other order API anywhere in the region.
        for forbidden in ("OrderSend", "Buy(", "Sell(", "PositionOpen", "PositionModify", "OrderDelete",
                          "TRADE_ACTION_", "MqlTradeRequest", "trade.", "runtimeEnabled", "GlobalVariableSet",
                          "GlobalVariableDel", "InpStartEnabled", "InpAllowNewEntries", "MGX_EXECUTION_BUILD_ENABLED",
                          "accountProfileAllowsValidation=", "dailyLock=", "equityDrawdownLock=",
                          "OrderClose", "ClosePositionBy", "PositionCloseBy"):
            self.assertNotIn(forbidden, DEMO, forbidden)
        # The view only shows live close buttons from the model; RESUME (i==0) is never live.
        controls = body(EA, "void MGXDbPaintControls(")
        self.assertIn("bool live=(i>0 && mgxDbCloseEnabled);", controls)
        self.assertIn("MGXDemoCloseRefreshModel();", body(EA, "void MGXDbCollect()"))
        # Region sits before OnChartEvent/OnInit, outside the legacy handler.
        self.assertLess(EA.index("//@@MGX_DEMO_CLOSE_END"), EA.index("int OnInit()"))

    def test_view_region_has_no_account_or_order_access(self):
        for forbidden in ("AccountInfo", "PositionGet", "PositionSelect", "PositionsTotal", "HistorySelect", "GlobalVariable", "OrderCalc",
                          "SymbolInfo", "AuditEvent(", "runtimeEnabled"):
            self.assertNotIn(forbidden, VIEW, forbidden)

    def test_refresh_is_throttled_and_has_timer(self):
        interval = int(re.search(r"#define MGX_DB_REFRESH_MS\s+(\d+)", DB).group(1))
        self.assertGreaterEqual(interval, 500)  # <= 2 Hz
        self.assertLessEqual(interval, 1000)
        refresh = body(EA, "void MGXDashboardRefresh(")
        self.assertIn("GetTickCount()", refresh)
        self.assertIn("<(uint)MGX_DB_REFRESH_MS", refresh)
        self.assertIn("EventSetMillisecondTimer(MGX_DB_REFRESH_MS)", body(EA, "void MGXDashboardInit()"))
        self.assertIn("MGXDashboardRefresh(false);", body(EA, "void OnTimer()"))
        self.assertIn("MGXDashboardRefresh(false);", body(EA, "void UpdatePanel()"))
        perf = body(EA, "void MGXDbCollectPerformance()")
        self.assertIn("<(uint)MGX_DB_PERF_MS", perf)

    def test_no_per_tick_object_recreation(self):
        refresh = body(EA, "void MGXDashboardRefresh(")
        for forbidden in ("ObjectCreate(", "ObjectDelete(", "ObjectsDeleteAll(", "MGXDashboardBuild(",
                          "CreateBitmapLabel("):
            self.assertNotIn(forbidden, refresh)
        build_callers = re.findall(r"MGXDashboardBuild\(\);", EA)
        # Init and minimise/expand only.
        self.assertEqual(len(build_callers), 2)

    def test_never_fabricates_values(self):
        collect = body(EA, "void MGXDbCollect()")
        self.assertGreaterEqual(collect.count("MGX_S_NA"), 5)
        self.assertIn("MathIsValidNumber", collect)
        self.assertIn("dayStartEquity>0.0", collect)
        self.assertIn("equityPeak>0.0", collect)
        self.assertIn("MGX_S_NO_MARGIN", collect)
        self.assertIn("MGX_S_NO_QUOTE", collect)
        perf = body(EA, "void MGXDbCollectPerformance()")
        self.assertIn("mgxDbPerfVal[i]=MGX_DB_DASH;", perf)
        self.assertIn("if(count==0)\n      return;", perf)
        self.assertIn('#define MGX_DB_DASH        "\\x2014"', EA)

    def test_signal_voters_show_real_shadow_votes(self):
        voters = body(EA, "void MGXDbPaintVoters(") + body(EA, "void MGXDbPaintVoteStrip(") + body(EA, "void MGXDbShadowBadge(")
        self.assertIn("MGX_S_SHADOW", voters)
        self.assertIn("mgxDbVStance[i]", voters)
        self.assertIn("MGX_S_ST_WAIT", voters)  # nothing is shown as a vote before data exists
        for token in ('"Trend"', '"Momentum"', '"Structure"', '"DXY"', '"Volatility"',
                      '"Session"', '"Spread"', '"News"', '"BUY"', '"SELL"', '"NEUTRAL"'):
            self.assertIn(token, EN_TABLE, token)

    def test_shows_required_tabs_and_fields(self):
        for token in (
            '"Overview"', '"Risk"', '"Prop"', '"Trades"', '"Stats"', '"Log"', '"Device"', '"Market"', '"Votes"',
            '"Balance"', '"Equity"', '"Day P/L"', '"Margin level"', '"Daily drawdown"', '"Total drawdown"',
            '"Open risk (to SL)"', '"Exposure by symbol"', '"Win rate (90d)"', '"Profit factor (90d)"',
            '"Max drawdown (90d)"', '"Latest audit events"', '"Device ID (terminal hash)"', '"Sydney"',
            '"Tokyo"', '"London"', '"New York"', '"Tehran"', '"UNAVAILABLE (fail-closed)"',
            '"OK (TESTER AUTO-INIT)"',
        ):
            self.assertIn(token, EN_TABLE, token)
        paint = body(EA, "void MGXDbPaint()")
        for fn in ("MGXDbPaintRisk(", "MGXDbPaintProp(", "MGXDbPaintPositions(", "MGXDbPaintPerformance(",
                   "MGXDbPaintEvents(", "MGXDbPaintDevice(", "MGXDbPaintOverview(", "MGXDbPaintSessions(",
                   "MGXDbPaintVoters(", "MGXDbPaintControls("):
            self.assertIn(fn, paint)
        self.assertIn("mgxDbTab==MGX_DB_TAB_PROP && mgxDbPropVisible", paint)

    def test_audit_events_feed_the_events_tab(self):
        audit = body(EA, "void AuditEvent(")
        self.assertTrue(audit.split("{", 1)[1].lstrip().startswith("MGXDbRecordEvent("))
        self.assertLess(EA.index("void MGXDbRecordEvent("), EA.index("void AuditEvent("))

    def test_dark_theme_palette(self):
        for token in ("MGX_DB_C_BG        0xFF121417", "MGX_DB_C_CARD      0xFF1A1D21",
                      "MGX_DB_C_ACCENT    0xFF10B981", "MGX_DB_C_TEXT      0xFFF2F4F5",
                      "MGX_DB_C_RED       0xFFFF7B7B", "MGX_DB_C_AMBER     0xFFF59E0B"):
            self.assertIn(token, VIEW)

    def test_text_is_sized_by_em_and_never_below_14px(self):
        # FontSet takes the cell height, so sizes are converted from em with the font's cell ratio.
        self.assertIn("MGXDbCellRatio(name)", body(EA, "void MGXDbSetFont("))
        self.assertIn('StringFind(font,"Vazirmatn")>=0) return(1.709)', body(EA, "double MGXDbCellRatio("))
        sizes = {k: int(v) for k, v in re.findall(r"#define MGX_DB_FS_(\w+)\s+(\d+)", VIEW)}
        self.assertGreaterEqual(min(sizes.values()), 14)
        self.assertGreaterEqual(sizes["XL"], 24)
        self.assertGreaterEqual(sizes["TITLE"], 20)
        # painters use the named scale, never a bare size below it
        for call in re.findall(r"MGXDbLatin\(([^;]*)\);", VIEW):
            self.assertGreaterEqual(int(call.split(",")[-2]) if call.split(",")[-2].strip().isdigit() else 14, 14)
        self.assertIn("MathMax(0.85,", body(EA, "double MGXDbComputeScale()"))

    def test_palette_meets_wcag_aa(self):
        def lum(c):
            def f(v):
                v /= 255.0
                return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * f((c >> 16) & 255) + 0.7152 * f((c >> 8) & 255) + 0.0722 * f(c & 255)

        def ratio(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)

        col = {k: int(v, 16) for k, v in re.findall(r"#define MGX_DB_C_(\w+)\s+0xFF([0-9A-Fa-f]{6})", VIEW)}
        for fg in ("TEXT", "MUTED", "ACCENT", "AMBER", "RED", "BLUE", "BTN_OFF_T"):
            for bg in ("BG", "CARD", "CARD2"):
                self.assertGreaterEqual(ratio(col[fg], col[bg]), 4.5, (fg, bg))
        self.assertGreaterEqual(ratio(col["TEXT"], col["CARD"]), 14.0)
        self.assertGreaterEqual(ratio(col["MUTED"], col["CARD"]), 7.0)
        for fg, bg in (("ACCENT", "ACCENT_BG"), ("AMBER", "AMBER_BG"), ("RED", "RED_BG"), ("BTN_OFF_T", "BTN_OFF")):
            self.assertGreaterEqual(ratio(col[fg], col[bg]), 4.5, (fg, bg))

    def test_drag_and_position_memory(self):
        mouse = body(EA, "bool MGXDbHandleMouse(")
        self.assertIn("ChartSetInteger(0,CHART_MOUSE_SCROLL,false)", mouse)
        self.assertIn("ChartSetInteger(0,CHART_MOUSE_SCROLL,mgxDbScrollPrev)", mouse)
        self.assertIn("MGXDbSaveUi();", mouse)
        self.assertIn("ly<MGX_DB_HEAD_H", mouse)
        self.assertIn('MGXDbUiKey("X")', body(EA, "bool MGXDbLoadUi()"))

    def test_onchartevent_dispatches_dashboard_first_and_keeps_legacy_pause(self):
        event = EA[EA.index("void OnChartEvent("):]
        self.assertTrue(event.split("{", 1)[1].lstrip().startswith(
            "if(MGXDashboardHandleChartEvent(id,lparam,dparam,sparam))"))
        self.assertIn("MGX_CHART_ACTION_BLOCKED", event)
        self.assertIn("GlobalVariableSet(pauseKey,1.0)", event)

    def test_legacy_panel_only_when_dashboard_inactive(self):
        init = body(EA, "int OnInit()")
        self.assertRegex(
            init,
            r"if\(mgxDbActive\)\s+MGXDashboardInit\(\);\s+else\s+\{\s+CreateButton\(buttonToggle")


if __name__ == "__main__":
    unittest.main()
