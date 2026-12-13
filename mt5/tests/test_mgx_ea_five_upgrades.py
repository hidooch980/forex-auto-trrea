"""Source-level and parity tests for the five MGX EA upgrades.

These are static checks over the MQL5 source plus behavioural tests of the
Python mirrors. They are not a MetaEditor compile (G2) or Strategy Tester (G3)
result; both gates remain NOT RUN.
"""
from pathlib import Path
import re
import unittest

from mgx import account_survival, ea_command_contract

ROOT = Path(__file__).resolve().parents[2]
EA = (ROOT / "mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


def body(start_marker, end_marker):
    start = EA.index(start_marker)
    return EA[start:EA.index(end_marker, start)]


NEW_BLOCK = body("#define MGX_COMMAND_COLUMNS", "string MGXAccountMarginModeText()")
VETO = body("string MGX_VETO_CHECK(", "string MGX_ExitProposalCheck(")
EXIT = body("string MGX_ExitProposalCheck(", "string MGX_CheckCommandExitProposal(")
TICK = body("void OnTick()", "//| Persist idempotent raw deal evidence before risk-state handling.")


def reasons_in(source):
    return set(re.findall(r'MGXAppendReason\(reasons,"([a-z_]+)"\)', source))


class ContractAndLockTests(unittest.TestCase):
    def test_contract_version_define_matches_python_and_schema(self):
        self.assertIn('#define MGX_CONTRACT_VERSION "1.0"', EA)
        self.assertEqual(ea_command_contract.CONTRACT_VERSION, "1.0")
        self.assertEqual(ea_command_contract.load_schema()["x-mgx-contract-version"], "1.0")

    def test_mql_column_order_matches_schema(self):
        columns = re.findall(r'case (\d+): return\("([a-z_0-9]+)"\);', body("string MGXCommandColumn(", "string MGXProfileId("))
        self.assertEqual(tuple(name for _, name in sorted(columns, key=lambda c: int(c[0]))),
                         ea_command_contract.COLUMN_ORDER)
        self.assertIn("#define MGX_COMMAND_COLUMNS 15", EA)
        self.assertEqual(len(ea_command_contract.COLUMN_ORDER), 15)

    def test_execution_locks_remain_false_and_new_code_never_trades(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("input bool               InpStartEnabled=false;", EA)
        self.assertIn("input bool               InpAllowNewEntries=false;", EA)
        for forbidden in ("trade.", "PlaceEntry", "OrderSend", "PositionModify", "PositionClose",
                          "OrderDelete", "runtimeEnabled=true", "ManagePositions("):
            self.assertNotIn(forbidden, NEW_BLOCK, forbidden)
        self.assertIn("MGX_ProcessCommandShadow();", TICK)
        for forbidden in ("ManagePositions();", "GetSignal(", "PlaceEntry(", "IsNewBar()"):
            self.assertNotIn(forbidden, TICK)
        self.assertEqual(EA.count("trade.Buy("), 1)
        self.assertEqual(EA.count("trade.Sell("), 1)

    def test_veto_reasons_match_python_mirror(self):
        python_source = (ROOT / "mgx/ea_command_contract.py").read_text(encoding="utf-8")
        start = python_source.index("def ea_veto_check(")
        end = python_source.index("def exit_proposal_check(")
        python_reasons = set(re.findall(r'"([a-z_]+)"', python_source[start:end])) & reasons_in(EA)
        self.assertEqual(reasons_in(VETO), python_reasons | {"contract_invalid"})
        for token in ("SpreadAllowed()", "FreeMarginAllowed(", "dailyLock", "equityDrawdownLock",
                      "CountOwnPositions()", "CountAccountPositions()", "AggregateOpenRiskAllowed(",
                      "accountProfileAllowsValidation", 'fields[9]=="BLOCK"', "RiskStateChecksum(payload)",
                      "TimeGMT()", "mgxLastCommandSeq"):
            self.assertIn(token, VETO, token)

    def test_exit_check_reasons_match_python_mirror(self):
        python_source = (ROOT / "mgx/ea_command_contract.py").read_text(encoding="utf-8")
        start = python_source.index("def exit_proposal_check(")
        python_reasons = set(re.findall(r'reasons.append\("([a-z_]+)"\)', python_source[start:]))
        python_reasons.add("invalid_input")
        self.assertEqual(reasons_in(EXIT), python_reasons)
        self.assertIn("SYMBOL_TRADE_STOPS_LEVEL", NEW_BLOCK)
        self.assertIn("SYMBOL_TRADE_FREEZE_LEVEL", NEW_BLOCK)
        self.assertIn("SYMBOL_VOLUME_STEP", NEW_BLOCK)


class DynamicRiskParityTests(unittest.TestCase):
    def test_throttle_constants_match_python(self):
        defines = dict(re.findall(r"#define (MGX_(?:DD|SPREAD)_THROTTLE_[A-Z_]+) ([0-9.]+)", EA))
        self.assertEqual(float(defines["MGX_DD_THROTTLE_REDUCE_AT"]), account_survival.DAILY_DD_THROTTLE_REDUCE_AT)
        self.assertEqual(float(defines["MGX_DD_THROTTLE_BLOCK_AT"]), account_survival.DAILY_DD_THROTTLE_BLOCK_AT)
        self.assertEqual(float(defines["MGX_DD_THROTTLE_REDUCED_MULTIPLIER"]),
                         account_survival.DAILY_DD_THROTTLE_REDUCED_MULTIPLIER)
        self.assertEqual(float(defines["MGX_SPREAD_THROTTLE_START_RATIO"]), account_survival.SPREAD_THROTTLE_START_RATIO)
        self.assertEqual(float(defines["MGX_SPREAD_THROTTLE_FLOOR_MULTIPLIER"]),
                         account_survival.SPREAD_THROTTLE_FLOOR_MULTIPLIER)

    def test_profile_limits_table_matches_python_and_only_demo_is_eligible(self):
        table = body("bool MGX_ProfileLimits(", "double MGX_DailyDrawdownThrottle(")
        rows = re.findall(
            r"case MGX_PROFILE_([A-Z_]+):\s*eligible=(true|false); maxRiskPct=([0-9.]+); "
            r"dailyLossPct=([0-9.]+); maxDdPct=([0-9.]+); maxPositions=(\d+);", table)
        parsed = {name: {"eligible": flag == "true", "max_risk_pct": float(r), "daily_loss_pct": float(d),
                         "max_dd_pct": float(m), "max_positions": int(p)}
                  for name, flag, r, d, m, p in rows}
        self.assertEqual(parsed, account_survival.EA_PROFILE_LIMITS)
        self.assertEqual({k for k, v in parsed.items() if v["eligible"]}, {"DEMO"})

    def test_calculate_lots_applies_profile_cap_and_throttles(self):
        lots = body("double CalculateLots(bool isBuy,double entryPrice,double stopPrice)", "bool SessionAllowed()")
        self.assertIn("MGX_EffectiveRiskPercent()", lots)
        effective = body("double MGX_EffectiveRiskPercent()", "void MGXAppendReason(")
        for token in ("MGX_DailyDrawdownThrottle(", "MGX_SpreadRiskMultiplier(", "!eligible",
                      "MathMin(InpRiskPercent,maxRiskPct)", "MathMin(InpMaxDailyLossPercent,dailyLossPct)"):
            self.assertIn(token, effective)


class RestartRecoveryTests(unittest.TestCase):
    def test_unresolved_journal_after_restart_latches_unhealthy_and_vetoes_commands(self):
        init = body("int OnInit()", "void OnDeinit(")
        locked = init.index("if(mgxOrderLifecycle.Locked())")
        self.assertIn("stateHealthy=false;", init[locked:locked + 200])
        self.assertIn("ORDER_JOURNAL_UNRESOLVED_RECOVERED", init)
        self.assertIn("if(!stateHealthy || !dailyStateHealthy", TICK)
        self.assertIn('MGXAppendReason(reasons,"state_unhealthy")', VETO)
        # Python reference journal: an unresolved intent survives restart and blocks new intents.
        import tempfile
        from mgx.order_lifecycle import Intent, OrderJournal
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "orders.jsonl"
            intent = Intent.create(account="demo-1", server="Broker-Demo", symbol="EURUSD",
                                   timeframe="M15", signal_bar=1796800000, direction="BUY",
                                   magic=63012026, requested_volume=0.1,
                                   stop_loss=1.08, take_profit=1.1)
            OrderJournal(path, account="demo-1", server="Broker-Demo").record_intent(intent)
            restored = OrderJournal(path, account="demo-1", server="Broker-Demo")
            self.assertFalse(restored.may_submit_new_intent())
            self.assertEqual(restored.unresolved_intents(), (intent.intent_id,))
        state = ea_command_contract.EaLocalState(
            symbol="EURUSD", profile_id="DEMO", profile_allows_validation=True, state_healthy=False,
            daily_lock=False, equity_drawdown_lock=False, spread_allowed=True, free_margin_allowed=True,
            aggregate_open_risk_allowed=True, own_positions=0, max_positions_per_symbol=1,
            account_positions=0, max_total_positions=3, allow_long=True, allow_short=True,
            local_risk_cap_percent=0.5)
        from datetime import datetime, timezone
        from mgx.market_regime import RegimeGateDecision
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        record = ea_command_contract.build_command(
            seq=1, profile_id="DEMO", symbol="EURUSD", side="BUY", base_risk_percent=0.25,
            regime_gate=RegimeGateDecision("ALLOW", 1.0, "RANGE", "RANGE", ()), now_utc=now)
        verdict, reasons = ea_command_contract.ea_veto_check(record, state, now_utc=now)
        self.assertEqual(verdict, "WOULD_VETO")
        self.assertIn("state_unhealthy", reasons)

    def test_missing_risk_baseline_after_restart_fails_closed(self):
        resolver = body("string MGX_CheckCommandExitProposal(", "void MGX_ProcessCommandShadow()")
        self.assertIn("GlobalVariableCheck(riskKey) ? GlobalVariableGet(riskKey) : -1.0", resolver)
        self.assertIn('MGXAppendReason(reasons,"risk_baseline_missing")', EXIT)
        self.assertIn("RISK_BASELINE_MISSING", EA)
        verdict, reasons = ea_command_contract.exit_proposal_check(
            is_buy=True, current_sl=1.098, proposed_sl=1.1, bid=1.103, ask=1.1031, point=0.00001,
            stops_level_points=0, freeze_level_points=0, position_volume=0.1, close_fraction=0.0,
            volume_step=0.01, volume_min=0.01, initial_risk_baseline=-1.0)
        self.assertEqual((verdict, reasons), ("WOULD_VETO", ("risk_baseline_missing",)))

    def test_shadow_processing_never_replays_old_sequence(self):
        shadow = body("void MGX_ProcessCommandShadow()", "string MGXAccountMarginModeText()")
        self.assertIn("if(seq<=mgxLastCommandSeq)", shadow)
        self.assertIn("execution=LOCKED", shadow)
        self.assertIn("MGX_COMMAND_FILE_INVALID", shadow)


if __name__ == "__main__":
    unittest.main()
