from pathlib import Path
import re
import unittest

EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


class ExpertAdvisorSourceTests(unittest.TestCase):
    def test_trading_disabled_by_default(self):
        self.assertIn("input bool               InpStartEnabled=false", EA)
        self.assertIn("input bool               InpAllowNewEntries=false", EA)

    def test_hard_risk_gates_present(self):
        for token in ("InpMaxDailyLossPercent", "InpMaxEquityDrawdownPercent",
                      "InpMaxTradesPerDay", "InpMaxPositionsPerSymbol",
                      "InpMaxSpreadPoints", "InpMinFreeMarginPercent"):
            self.assertIn(token, EA)

    def test_reward_risk_input_validation_uses_declared_identifier(self):
        self.assertIn("input double             InpRewardRiskRatio=2.0;", EA)
        self.assertIn("InpRewardRiskRatio<=0.0", EA)
        self.assertNotRegex(EA, r"\bInpRewardRisk\b")

    def test_account_wide_risk_state_and_entry_caps(self):
        self.assertIn('InpMaxTotalPositions=3', EA)
        self.assertIn('CountAccountPositions()>=InpMaxTotalPositions', EA)
        self.assertIn('return(gvPrefix+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+(string)InpMagicNumber+"_"+suffix);', EA)
        self.assertIn('GlobalVariableSet(pauseKey,runtimeEnabled ? 0.0 : 1.0)', EA)
        self.assertIn('GlobalVariableGet(pauseKey)>0.5', EA)

    def test_daily_trade_counter_is_magic_scoped_not_chart_symbol_scoped(self):
        self.assertIn('int CountTodayEntries()', EA)
        self.assertNotIn('HistoryDealGetString(deal,DEAL_SYMBOL)!=_Symbol', EA)

    def test_shared_pause_fails_closed_and_daily_loss_switch_is_respected(self):
        self.assertIn('GlobalVariableSet(pauseKey,1.0)', EA)
        self.assertIn('GlobalVariableGet(pauseKey)>0.5', EA)
        self.assertIn('if(InpStopAfterDailyLoss && InpMaxDailyLossPercent>0.0', EA)
        self.assertIn('bool sharedPaused=', EA)
        self.assertIn('!sharedPaused && !dailyLock', EA)

    def test_account_wide_open_risk_uses_broker_currency_calculation(self):
        self.assertIn('InpMaxAggregateOpenRiskPercent=1.5', EA)
        self.assertIn('bool AggregateOpenRiskAllowed()', EA)
        self.assertIn('OrderCalcProfit(orderType,symbol,volume,openPrice,stopPrice,estimatedProfit)', EA)
        self.assertIn('if(stopPrice<=0.0)', EA)

    def test_initial_risk_is_persisted_by_position_identifier(self):
        self.assertIn('POSITION_IDENTIFIER', EA)
        self.assertIn('PositionRiskKey(identifier)', EA)
        self.assertIn('GlobalVariableSet(riskKey', EA)
        self.assertIn('double rMultiple=profitDistance/risk;', EA)

    def test_duplicate_bar_intent_and_cross_chart_mutex(self):
        self.assertIn('DUPLICATE_SUPPRESSED', EA)
        self.assertIn('GlobalVariableSetOnCondition(lockKey,now,current)', EA)
        self.assertIn('GlobalVariableSet(intentKey,(double)TimeCurrent())', EA)
        self.assertIn('SymbolStateKey("LAST_BAR")', EA)

    def test_local_audit_and_broker_constraints(self):
        self.assertIn('MGX_Audit_', EA)
        self.assertIn('TRADE_TRANSACTION_DEAL_ADD', EA)
        self.assertIn('SYMBOL_TRADE_FREEZE_LEVEL', EA)
        self.assertIn('SYMBOL_TRADE_TICK_SIZE', EA)
        self.assertIn('TRADE_RETCODE_DONE_PARTIAL', EA)

    def test_account_wide_open_risk_uses_broker_currency_calculation(self):
        self.assertIn('InpMaxAggregateOpenRiskPercent=1.5', EA)
        self.assertIn('bool AggregateOpenRiskAllowed(double additionalRiskCash)', EA)
        self.assertIn('OrderCalcProfit(orderType,symbol,volume,openPrice,stopPrice,estimatedProfit)', EA)
        self.assertIn('AggregateOpenRiskAllowed(MathMax(0.0,-projectedProfit))', EA)
        self.assertIn('if(stopPrice<=0.0)', EA)

    def test_initial_risk_is_persisted_by_position_identifier(self):
        self.assertIn('POSITION_IDENTIFIER', EA)
        self.assertIn('PositionRiskKey(identifier)', EA)
        self.assertIn('GlobalVariableSet(riskKey', EA)
        self.assertIn('double rMultiple=profitDistance/risk;', EA)

    def test_duplicate_bar_intent_and_cross_chart_mutex(self):
        self.assertIn('DUPLICATE_SUPPRESSED', EA)
        self.assertIn('GlobalVariableSetOnCondition(lockKey,now,current)', EA)
        self.assertIn('GlobalVariableSet(intentKey,(double)TimeCurrent())', EA)
        self.assertIn('SymbolStateKey("LAST_BAR")', EA)
        self.assertIn('GlobalVariableGet(pauseKey)<0.5', EA)

    def test_local_audit_and_broker_constraints(self):
        self.assertIn('MGX_Audit_', EA)
        self.assertIn('TRADE_TRANSACTION_DEAL_ADD', EA)
        self.assertIn('SYMBOL_TRADE_FREEZE_LEVEL', EA)
        self.assertIn('SYMBOL_TRADE_TICK_SIZE', EA)
        self.assertIn('TRADE_RETCODE_DONE_PARTIAL', EA)

    def test_no_martingale_or_grid_logic(self):
        self.assertNotRegex(EA.lower(), r"martingale|grid.?recovery|lot.?multiplier")

    def test_position_scope_uses_symbol_and_magic(self):
        self.assertIn("POSITION_SYMBOL", EA)
        self.assertIn("POSITION_MAGIC", EA)
        self.assertIn("InpManageOnlyThisMagic", EA)

    def test_protective_management_present(self):
        for token in ("InpUseBreakEven", "InpUseTrailingStop",
                      "PositionModify", "PositionClose"):
            self.assertIn(token, EA)

    def test_no_remote_endpoint_or_web_server(self):
        self.assertNotRegex(EA.lower(), r"https?://|webrequest\s*\(|socketcreate\s*\(")

    def test_live_trade_requires_all_runtime_gates(self):
        for token in ("TERMINAL_CONNECTED", "TERMINAL_TRADE_ALLOWED",
                      "MQL_TRADE_ALLOWED", "ACCOUNT_TRADE_ALLOWED",
                      "runtimeEnabled", "dailyLock"):
            self.assertIn(token, EA)


if __name__ == "__main__":
    unittest.main()
