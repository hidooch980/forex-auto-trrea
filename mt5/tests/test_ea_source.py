from pathlib import Path
import re
import unittest

EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


class ExpertAdvisorSourceTests(unittest.TestCase):
    def test_new_entries_disabled_by_default(self):
        self.assertIn("input bool               InpStartEnabled=false", EA)
        self.assertIn("input bool               InpAllowNewEntries=false", EA)

    def test_risk_limits_and_sizing_controls_exist(self):
        for token in (
            "InpRiskPercent", "InpMaxDailyLossPercent",
            "InpMaxEquityDrawdownPercent", "InpMaxAggregateOpenRiskPercent",
            "InpMaxTotalPositions", "InpMaxPositionsPerSymbol",
            "InpMaxTradesPerDay", "InpMaxSpreadPoints",
            "InpMinFreeMarginPercent",
        ):
            self.assertIn(token, EA)

    def test_pretrade_risk_includes_verified_commission_swap_and_adverse_slippage(self):
        self.assertIn('InpCostAssumptionsVerified=false', EA)
        self.assertIn('InpRoundTurnCostPerLotAccountCurrency=0.0', EA)
        self.assertIn('InpSwapReservePerLotAccountCurrency=0.0', EA)
        self.assertIn('InpSlippagePointsPerSide=0', EA)
        self.assertIn('bool EstimatePreTradeRiskPerLot', EA)
        self.assertIn('!InpCostAssumptionsVerified', EA)
        self.assertIn('InpRoundTurnCostPerLotAccountCurrency<0.0', EA)
        self.assertIn('InpSwapReservePerLotAccountCurrency<0.0', EA)
        self.assertIn('adverseEntry=isBuy ? entryPrice+slipDistance : entryPrice-slipDistance', EA)
        self.assertIn('adverseStop=isBuy ? stopPrice-slipDistance : stopPrice+slipDistance', EA)
        self.assertIn('InpRoundTurnCostPerLotAccountCurrency+', EA)
        self.assertIn('InpSwapReservePerLotAccountCurrency;', EA)
        self.assertIn('double requestedLots=riskCash/lossPerLot;', EA)
        self.assertIn('double projectedRisk=totalRiskPerLot*lots;', EA)
        self.assertIn('COST_ASSUMPTIONS_UNVERIFIED', EA)
        self.assertIn('PRETRADE_COST_ESTIMATE', EA)

    def test_reward_risk_identifier_is_consistent(self):
        self.assertIn("input double             InpRewardRiskRatio=2.0;", EA)
        self.assertIn("InpRewardRiskRatio<=0.0", EA)
        self.assertNotRegex(EA, r"\bInpRewardRisk\b")

    def test_durable_risk_snapshot_is_account_and_magic_scoped(self):
        self.assertIn("MGX_RiskState_", EA)
        self.assertIn("RiskStateFileName()", EA)
        self.assertIn('fields[1]!=(string)AccountInfoInteger(ACCOUNT_LOGIN)', EA)
        self.assertIn('fields[2]!=(string)InpMagicNumber', EA)
        self.assertIn('fields[3]!=RiskScopeHash()', EA)

    def test_durable_risk_snapshot_uses_checksum_and_atomic_replacement(self):
        self.assertIn("RiskStateChecksum(payload)", EA)
        self.assertIn("FileFlush(handle)", EA)
        self.assertIn("FileMove(tempName,FILE_COMMON,RiskStateFileName(),FILE_COMMON|FILE_REWRITE)", EA)
        self.assertIn("MGX_RISK_STATE_V1", EA)

    def test_snapshot_restore_never_reduces_live_peak_or_clears_same_day_latch(self):
        start = EA.index("bool LoadOrMigrateRiskSnapshot()")
        end = EA.index("bool PersistRiskSnapshot()", start)
        loader = EA[start:end]
        self.assertIn("double livePeak=GlobalVariableGet(peakKey)", loader)
        self.assertIn("if(!MathIsValidNumber(livePeak) || livePeak<=0.0)", loader)
        self.assertIn("liveDayValue<20000101.0", loader)
        self.assertIn("!MathIsValidNumber(liveDayEq) || liveDayEq<=0.0", loader)
        self.assertIn("liveLock>1.0", loader)
        self.assertIn("savedDailyLock=true", loader)
        self.assertIn("if(liveDay==savedDay)", loader)
        self.assertIn("savedDailyLock=true", loader)
        self.assertIn("if(ok && merged)", loader)
        self.assertIn("WriteRiskSnapshotUnlocked()", loader)


    def test_snapshot_restore_never_treats_corrupt_live_lock_as_unlocked(self):
        start = EA.index("bool LoadOrMigrateRiskSnapshot()")
        end = EA.index("bool PersistRiskSnapshot()", start)
        loader = EA[start:end]
        self.assertIn("!MathIsValidNumber(liveLock)", loader)
        self.assertIn("liveLock<0.0", loader)
        self.assertIn("liveLock>1.0", loader)
        self.assertIn("savedDailyLock=true", loader)
        self.assertIn("Without the day marker", loader)
        self.assertIn("savedDailyLock=true;\n         merged=true;", loader)

    def test_durable_snapshot_lock_is_exclusive_across_charts(self):
        self.assertIn("RiskStateLockName()", EA)
        self.assertIn("FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON", EA)
        self.assertNotIn("FILE_SHARE_WRITE|FILE_COMMON", EA)

    def test_missing_or_corrupt_durable_state_fails_closed(self):
        self.assertIn("DURABLE_RISK_STATE_UNAVAILABLE", EA)
        self.assertIn("dailyStateHealthy=false", EA)
        self.assertIn("if(exists)", EA)
        self.assertIn("else\n      ok=false", EA)
        self.assertNotIn("legacyComplete=", EA)

    def test_runtime_global_variable_expiry_reloads_durable_snapshot_before_rollover(self):
        start = EA.index("void RefreshRiskState()")
        end = EA.index("bool IsNewBar()", start)
        refresh = EA[start:end]
        self.assertIn("bool sharedRiskKeysPresent=", refresh)
        for key in ("DAY", "DAY_EQ", "PEAK_EQ"):
            self.assertIn('GlobalVariableCheck(StateKey("' + key + '"))', refresh)
        self.assertIn("if(!durableStateLoaded || !sharedRiskKeysPresent)", refresh)
        self.assertLess(refresh.index("LoadOrMigrateRiskSnapshot()"),
                        refresh.index("EnsureDailyState(today,equity)"))

    def test_global_variable_expiry_can_recover_from_durable_snapshot(self):
        self.assertIn("GlobalVariableSet(peakKey,savedPeak)", EA)
        self.assertIn("if(!durableStateLoaded || !sharedRiskKeysPresent)", EA)
        self.assertIn("DURABLE_RISK_STATE_RELOAD_FAILED", EA)

    def test_daily_risk_state_is_shared_by_account_and_magic(self):
        self.assertIn("return(gvPrefix+RiskScopeHash()+\"_\"+suffix);", EA)
        self.assertNotIn('"_"+_Symbol+"_"+suffix', EA)

    def test_global_risk_keys_are_broker_scoped(self):
        self.assertIn("string RiskScopeHash()", EA)
        self.assertIn("ulong hashA=2166136261", EA)
        self.assertIn("ulong hashB=2246822519", EA)
        self.assertIn("AccountInfoString(ACCOUNT_SERVER)", EA)
        self.assertIn("AccountInfoString(ACCOUNT_CURRENCY)", EA)
        self.assertIn("return(gvPrefix+RiskScopeHash()+\"_\"+suffix);", EA)
        self.assertIn("return(gvPrefix+RiskScopeHash()+\"_R_\"+(string)identifier);", EA)

    def test_symbol_state_keys_stay_below_terminal_global_variable_name_limit(self):
        self.assertIn("string SymbolStateHash()", EA)
        self.assertIn("RiskScopeHash()+\"_S\"+SymbolStateHash()+\"_\"+suffix", EA)
        self.assertIn("63-char limit", EA)

    def test_broker_mismatch_cannot_load_another_brokers_snapshot(self):
        self.assertIn("RiskScopeHash()+\".csv\"", EA)
        self.assertIn("fields[3]!=RiskScopeHash()", EA)
        self.assertIn("StringLen(AccountInfoString(ACCOUNT_SERVER))==0", EA)

    def test_daily_risk_lock_is_latched_and_never_cleared_by_normal_refresh(self):
        self.assertIn('dailyLockKey=StateKey("DAILY_LOCK")', EA)
        self.assertIn("GlobalVariableSetOnCondition(dailyLockKey,1.0,0.0)", EA)
        self.assertNotIn("GlobalVariableSet(dailyLockKey,dailyLock ? 1.0 : 0.0)", EA)
        start = EA.index("bool SaveRiskState()")
        end = EA.index("void LoadRiskState()", start)
        save = EA[start:end]
        self.assertIn("one-way latch during the broker-server day", save)
        self.assertIn("if(dailyLock && !GlobalVariableSetOnCondition", save)

    def test_daily_rollover_is_serialized_and_commits_day_marker_last(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        rollover = EA[start:end]
        self.assertIn('dayRolloverLockKey=StateKey("DAY_ROLLOVER_LOCK")', EA)
        self.assertIn("GlobalVariableSetOnCondition(dayRolloverLockKey,token,0.0)", rollover)
        self.assertIn("if(current>0.0)", rollover)
        self.assertIn("stale non-zero lock is deliberately fail-closed", rollover)
        self.assertNotIn("TimeLocal()-leaseStart", rollover)
        self.assertIn('GlobalVariableSet(dayEqKey,equity)', rollover)
        self.assertIn('GlobalVariableSet(dailyLockKey,0.0)', rollover)
        self.assertIn('GlobalVariableSet(dayKey,(double)today)', rollover)
        self.assertIn("// DAY is the commit marker and is written last.", rollover)
        self.assertIn("GlobalVariableSetOnCondition(dayRolloverLockKey,0.0,token)", rollover)

    def test_peak_equity_update_uses_compare_and_swap_maximum(self):
        start = EA.index("bool UpdateSharedMaximum(")
        end = EA.index("bool EnsureDailyState(", start)
        update = EA[start:end]
        self.assertIn("GlobalVariableSetOnCondition(key,value,current)", update)
        self.assertIn("if(current>=value)", update)
        self.assertIn('UpdateSharedMaximum(StateKey("PEAK_EQ"),equityPeak)', EA)

    def test_historical_peak_is_initialized_only_during_first_bootstrap(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        rollover = EA[start:end]
        self.assertIn("bool hasDayKey=GlobalVariableCheck(dayKey)", rollover)
        self.assertIn("bool hasPeakKey=GlobalVariableCheck(peakKey)", rollover)
        self.assertIn("!hasDayEqKey || !hasPeakKey || !hasDailyLockKey", rollover)
        self.assertIn("Partial state without a day marker is ambiguous", rollover)
        self.assertIn("GlobalVariableSet(peakKey,equity)", rollover)
        self.assertIn("Forward-only rollover", rollover)

    def test_missing_historical_peak_blocks_entries_instead_of_resetting_drawdown(self):
        start = EA.index("void LoadRiskState()")
        end = EA.index("void RefreshRiskState()", start)
        load = EA[start:end]
        self.assertIn("PEAK_EQUITY_STATE_MISSING", load)
        self.assertIn("stateHealthy=false", load)
        self.assertNotIn(": equity;", load)

    def test_invalid_broker_time_cannot_initialize_or_roll_back_daily_state(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        ensure = EA[start:end]
        self.assertIn("IsValidRiskDayValue((double)today)", ensure)
        helper_start = EA.index("bool IsValidRiskDayValue(")
        helper_end = EA.index("bool IsValidDailyLockValue(", helper_start)
        self.assertIn("MathFloor(value)!=value", EA[helper_start:helper_end])
        load_start = EA.index("void LoadRiskState()")
        load_end = EA.index("void RefreshRiskState()", load_start)
        load = EA[load_start:load_end]
        self.assertIn("datetime brokerNow=TimeCurrent()", load)
        self.assertIn("if(brokerNow<=0)", load)
        refresh_start = EA.index("void RefreshRiskState()")
        refresh_end = EA.index("bool IsNewBar()", refresh_start)
        refresh = EA[refresh_start:refresh_end]
        self.assertIn("if(brokerNow<=0)", refresh)

    def test_daily_state_failure_blocks_new_entries(self):
        self.assertIn('DAILY_STATE_INIT_FAILED', EA)
        self.assertIn('DAILY_STATE_REFRESH_FAILED', EA)
        self.assertIn("stateHealthy=false", EA)

    def test_transient_daily_rollover_contention_can_recover_without_enabling_entries(self):
        self.assertIn("bool dailyStateHealthy=true;", EA)
        start = EA.index("void RefreshRiskState()")
        end = EA.index("bool IsNewBar()", start)
        refresh = EA[start:end]
        self.assertIn("dailyStateHealthy=false", refresh)
        self.assertIn("dailyStateHealthy=true", refresh)
        self.assertIn("until a later refresh succeeds", refresh)
        tick_start = EA.index("void OnTick()")
        tick_end = EA.index("void OnTradeTransaction(", tick_start)
        tick = EA[tick_start:tick_end]
        self.assertIn("!stateHealthy || !dailyStateHealthy", tick)
        self.assertIn("!InpStartEnabled || !InpAllowNewEntries", tick)

    def test_daily_trade_counter_is_magic_scoped_across_symbols(self):
        self.assertIn("int CountTodayEntries()", EA)
        self.assertIn("DEAL_MAGIC", EA)
        self.assertNotIn('HistoryDealGetString(deal,DEAL_SYMBOL)!=_Symbol', EA)
        self.assertIn("return(-1); // Fail closed when account history is unavailable", EA)

    def test_entry_mutex_rechecks_shared_daily_lock_not_only_local_cache(self):
        start = EA.index("bool PlaceEntry(bool isBuy,double atr)")
        end = EA.index("void ManagePositions()", start)
        entry = EA[start:end]
        self.assertIn("bool sharedDailyUnlocked=GlobalVariableCheck(dailyLockKey)", entry)
        self.assertIn("GlobalVariableGet(dailyLockKey)<0.5", entry)
        self.assertIn("stateHealthy && dailyStateHealthy && tradesToday>=0", entry)
        self.assertNotIn("&& !dailyLock", entry)

    def test_shared_pause_and_permissions_fail_closed(self):
        for token in (
            'GlobalVariableSet(pauseKey,1.0)',
            'GlobalVariableGet(pauseKey)>0.5',
            'GlobalVariableGet(pauseKey)<0.5',
            '!InpStartEnabled',
            '!InpAllowNewEntries',
            'TERMINAL_CONNECTED',
            'TERMINAL_TRADE_ALLOWED',
            'MQL_TRADE_ALLOWED',
            'ACCOUNT_TRADE_ALLOWED',
        ):
            self.assertIn(token, EA)

    def test_panel_never_displays_armed_when_risk_state_is_unhealthy_or_locked(self):
        start = EA.index("void UpdatePanel()")
        end = EA.index("int OnInit()", start)
        panel = EA[start:end]
        self.assertIn("stateHealthy && dailyStateHealthy", panel)
        self.assertIn("sharedDailyUnlocked", panel)
        self.assertIn('"SAFE / PAUSED"', panel)
        self.assertNotIn("!sharedPaused && !dailyLock ? \"ARMED\"", panel)

    def test_aggregate_open_risk_includes_proposed_order(self):
        self.assertIn("bool AggregateOpenRiskAllowed(double additionalRiskCash)", EA)
        self.assertIn("OrderCalcProfit(orderType,symbol,volume,openPrice,stopPrice,estimatedProfit)", EA)
        self.assertIn("AggregateOpenRiskAllowed(projectedRisk)", EA)
        self.assertIn("stopPrice<=0.0", EA)

    def test_aggregate_risk_includes_all_account_positions_and_fails_closed(self):
        start = EA.index("bool AggregateOpenRiskAllowed(double additionalRiskCash)")
        end = EA.index("bool FreeMarginAllowed(", start)
        aggregate = EA[start:end]
        self.assertIn("PositionsTotal()", aggregate)
        self.assertIn('string symbol=PositionGetString(POSITION_SYMBOL)', aggregate)
        self.assertNotIn("POSITION_MAGIC", aggregate)
        self.assertNotIn("InpMagicNumber", aggregate)
        self.assertNotIn('PositionGetString(POSITION_SYMBOL)!=_Symbol', aggregate)
        self.assertIn("stopPrice<=0.0", aggregate)
        self.assertIn("ACCOUNT_POSITION_UNPROTECTED", aggregate)
        self.assertIn("ACCOUNT_POSITION_RISK_UNKNOWN", aggregate)
        self.assertIn("ticket==0 || !PositionSelectByTicket(ticket)", aggregate)
        self.assertIn("return(false)", aggregate)
        count_start = EA.index("int CountAccountPositions()")
        count_end = EA.index("int CountTodayEntries()", count_start)
        self.assertNotIn('PositionGetString(POSITION_SYMBOL)!=_Symbol', EA[count_start:count_end])

    def test_initial_risk_is_bound_to_exact_deal_position_identifier(self):
        self.assertIn("DEAL_POSITION_ID", EA)
        self.assertIn("StoreInitialRiskForDeal(trade.ResultDeal())", EA)
        self.assertIn("PositionRiskKey(positionIdentifier)", EA)
        self.assertIn("GlobalVariableSet(key,actualRisk)", EA)
        self.assertNotIn("StoreInitialRiskForLatestPosition", EA)
        self.assertIn("double rMultiple=profitDistance/risk;", EA)

    def test_netting_position_preserves_original_risk_baseline(self):
        start = EA.index("void StoreInitialRiskForDeal(ulong dealTicket)")
        end = EA.index("int DayKey(datetime value)", start)
        baseline = EA[start:end]
        self.assertIn("DEAL_POSITION_ID", baseline)
        self.assertIn("if(GlobalVariableCheck(key))", baseline)
        self.assertIn("Preserve valid baselines and the missing-baseline sentinel", baseline)

    def test_trade_event_does_not_overwrite_missing_risk_sentinel(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        transaction = EA[start:end]
        self.assertIn("if(!GlobalVariableCheck(riskKey))", transaction)
        self.assertNotIn("GlobalVariableGet(riskKey)<=0.0", transaction)
        self.assertIn("GlobalVariableSet(riskKey,-1.0)", transaction)

    def test_exit_deals_never_reconstruct_initial_risk_from_current_stop(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        transaction = EA[start:end]
        self.assertIn("entryType==DEAL_ENTRY_IN || entryType==DEAL_ENTRY_INOUT", transaction)
        self.assertIn("Exit/partial-close deals must never reconstruct R", transaction)

    def test_duplicate_bar_intent_and_cross_chart_mutex(self):
        for token in (
            'DUPLICATE_SUPPRESSED',
            'GlobalVariableSetOnCondition(lockKey,lockToken,0.0)',
            'GlobalVariableSet(intentKey,(double)TimeCurrent())',
            'SymbolStateKey("LAST_BAR")',
            'ENTRY_LOCK',
        ):
            self.assertIn(token, EA)

    def test_done_retcode_waits_for_durable_deal_evidence_before_filled_state(self):
        order_start = EA.index("bool PlaceEntryUnderLock(bool isBuy,double atr)")
        order_end = EA.index("bool PlaceEntry(bool isBuy,double atr)", order_start)
        order = EA[order_start:order_end]
        done_start = order.index("if(ok && retcode==TRADE_RETCODE_DONE)")
        done_end = order.index("else if(ok && (retcode==TRADE_RETCODE_DONE_PARTIAL", done_start)
        done_branch = order[done_start:done_end]
        self.assertIn('mgxOrderLifecycle.Transition(lifecycleIntentId,"ACCEPTED_WORKING"', done_branch)
        self.assertNotIn('mgxOrderLifecycle.Transition(lifecycleIntentId,"FILLED"', done_branch)
        event_start = EA.index("void OnTradeTransaction(")
        event_end = EA.index("void OnChartEvent(", event_start)
        event = EA[event_start:event_end]
        self.assertIn("mgxOrderLifecycle.RecordFillProgress(lifecycleIntentId,cumulativeFill", event)

    def test_late_deal_after_cancel_confirmation_preserves_fill_progress_and_lock(self):
        journal = Path("mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")
        self.assertIn('if(from=="CANCEL_PENDING")', journal)
        self.assertIn('to=="PARTIALLY_FILLED" || to=="FILLED"', journal)
        self.assertIn('if(from=="CANCELLED_PARTIAL")', journal)
        self.assertIn('to=="CANCELLED_PARTIAL" || to=="FILLED"', journal)
        self.assertIn('m_items[index].state=="CANCELLED_PARTIAL"', journal)
        self.assertIn('!IsAllowed(m_items[index].state,event)', journal)

    def test_partial_fill_acceptance_and_per_position_risk_mapping(self):
        order_start = EA.index("bool PlaceEntryUnderLock(bool isBuy,double atr)")
        order_end = EA.index("bool PlaceEntry(bool isBuy,double atr)", order_start)
        order = EA[order_start:order_end]
        self.assertIn("TRADE_RETCODE_DONE_PARTIAL", order)
        self.assertIn("TRADE_RETCODE_PLACED", order)
        self.assertIn("StoreInitialRiskForDeal(trade.ResultDeal())", order)

        event_start = EA.index("void OnTradeTransaction(")
        event_end = EA.index("void OnChartEvent(", event_start)
        event = EA[event_start:event_end]
        self.assertIn("trans.type!=TRADE_TRANSACTION_DEAL_ADD", event)
        self.assertIn("trans.position>0 && PositionSelectByTicket(trans.position)", event)
        self.assertIn("POSITION_IDENTIFIER", event)
        self.assertIn("PositionRiskKey(identifier)", event)
        self.assertIn("if(!GlobalVariableCheck(riskKey))", event)
        self.assertIn("GlobalVariableSet(riskKey,initialRisk)", event)
        self.assertIn("GlobalVariableSet(riskKey,-1.0)", event)
        self.assertIn("isExitDeal", event)
        risk_section_start = event.index("// Only an opening/in-out deal may establish a missing initial-risk baseline.")
        risk_event = event[risk_section_start:]
        self.assertNotIn("DEAL_ENTRY_OUT", risk_event)
        self.assertNotIn("DEAL_ENTRY_OUT_BY", risk_event)

    def test_cross_chart_entry_mutex_is_fail_closed_and_compare_and_swap_owned(self):
        start = EA.index("bool PlaceEntry(bool isBuy,double atr)")
        end = EA.index("void ManagePositions()", start)
        entry = EA[start:end]
        self.assertIn('StateKey("ENTRY_LOCK")', entry)
        self.assertIn("if(current>0.0)", entry)
        self.assertIn("Do not reclaim a non-zero lock by timeout", entry)
        self.assertIn("GlobalVariableSetOnCondition(lockKey,lockToken,0.0)", entry)
        self.assertIn("GlobalVariableSetOnCondition(lockKey,0.0,lockToken)", entry)
        self.assertIn("AggregateOpenRiskAllowed(0.0)", entry)
        self.assertIn("CountOwnPositions()<InpMaxPositionsPerSymbol", entry)
        self.assertIn("CountAccountPositions()<InpMaxTotalPositions", entry)

    def test_daily_rollover_mutex_rechecks_state_and_commits_day_marker_last(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        rollover = EA[start:end]
        self.assertIn('StateKey("DAY_ROLLOVER_LOCK")', EA)
        self.assertIn("if(current>0.0)", rollover)
        self.assertIn("Never steal a rollover lock based on elapsed wall-clock time", rollover)
        self.assertIn("Re-read every shared component after acquiring the lease", rollover)
        self.assertIn("GlobalVariableSet(dayKey,(double)today)==0", rollover)
        self.assertIn("DAY is the commit marker and is written last", rollover)
        self.assertIn("GlobalVariableSetOnCondition(dayRolloverLockKey,0.0,token)", rollover)

    def test_local_audit_and_broker_constraints(self):
        for token in (
            "MGX_Audit_", "TRADE_TRANSACTION_DEAL_ADD",
            "SYMBOL_TRADE_FREEZE_LEVEL", "SYMBOL_TRADE_TICK_SIZE",
            "TRADE_RETCODE_DONE_PARTIAL", "ORDER_INTENT",
            "ORDER_REJECTED", "SL_MODIFIED",
        ):
            self.assertIn(token, EA)

    def test_entry_lock_release_is_owner_checked_compare_and_swap(self):
        start = EA.index("bool PlaceEntry(bool isBuy,double atr)")
        end = EA.index("void ManagePositions()", start)
        lock_function = EA[start:end]
        self.assertIn("ChartID()%1000000", lock_function)
        self.assertIn("GlobalVariableSetOnCondition(lockKey,lockToken,0.0)", lock_function)
        self.assertIn("if(current>0.0)", lock_function)
        self.assertIn("Another chart instance owns the account-wide entry lock", lock_function)
        self.assertNotIn("TimeLocal()-lockStarted", lock_function)
        self.assertIn("GlobalVariableSetOnCondition(lockKey,0.0,lockToken)", lock_function)
        self.assertNotIn("GlobalVariableSet(lockKey,0.0);", lock_function)
        self.assertIn("MathIsValidNumber(current)", lock_function)


    def test_account_entry_and_daily_rollover_locks_are_never_stolen_by_timeout(self):
        entry_start = EA.index("bool PlaceEntry(bool isBuy,double atr)")
        entry_end = EA.index("void ManagePositions()", entry_start)
        entry = EA[entry_start:entry_end]
        rollover_start = EA.index("bool EnsureDailyState(")
        rollover_end = EA.index("bool SaveRiskState()", rollover_start)
        rollover = EA[rollover_start:rollover_end]
        for block in (entry, rollover):
            self.assertIn("if(current>0.0)", block)
            self.assertIn("GlobalVariableSetOnCondition", block)
            self.assertNotIn("leaseStart", block)
            self.assertNotIn("lockStarted", block)
            self.assertNotIn("TimeLocal()-", block)



    def test_oninit_rejects_unscoped_account_identity_and_zero_magic(self):
        start = EA.index("int OnInit()")
        end = EA.index("void OnDeinit(", start)
        init = EA[start:end]
        self.assertIn("AccountInfoInteger(ACCOUNT_LOGIN)<=0", init)
        self.assertIn("InpMagicNumber==0", init)
        self.assertIn("StringLen(AccountInfoString(ACCOUNT_SERVER))==0", init)
        self.assertIn("StringLen(AccountInfoString(ACCOUNT_CURRENCY))==0", init)
        self.assertIn("return(INIT_FAILED)", init)

    def test_oninit_rejects_nonfinite_and_out_of_range_risk_inputs(self):
        start = EA.index("int OnInit()")
        end = EA.index("void OnDeinit(", start)
        init = EA[start:end]
        for name in (
            "InpRiskPercent", "InpFixedLots", "InpMaxLots",
            "InpMinFreeMarginPercent", "InpMaxDailyLossPercent",
            "InpMaxEquityDrawdownPercent", "InpMaxAggregateOpenRiskPercent",
            "InpRSIBuyMin", "InpRSIBuyMax", "InpRSISellMin",
            "InpRSISellMax", "InpATRStopMultiplier",
            "InpRewardRiskRatio", "InpBreakEvenAtR",
            "InpTrailingStartR", "InpTrailingATRMultiplier",
        ):
            self.assertIn("MathIsValidNumber(" + name + ")", init)
        self.assertIn("InpRiskPercent>100.0", init)
        self.assertIn("InpMaxDailyLossPercent>100.0", init)
        self.assertIn("InpMaxEquityDrawdownPercent>100.0", init)
        self.assertIn("InpMaxAggregateOpenRiskPercent>100.0", init)
        self.assertIn("(InpLotMode!=MGX_LOT_FIXED && InpLotMode!=MGX_LOT_RISK_PERCENT)", init)
        self.assertIn("InpDeviationPoints<0", init)
        self.assertIn("InpMinStopPoints<1", init)
        self.assertIn("InpBreakEvenOffsetPoints<0", init)


    def test_every_floating_input_is_checked_for_finite_value(self):
        import re
        floating_inputs = re.findall(
            r"^\s*input\s+(?:double|float)\s+(\w+)\s*=",
            EA,
            re.MULTILINE,
        )
        self.assertTrue(floating_inputs)
        start = EA.index("int OnInit()")
        end = EA.index("void OnDeinit(", start)
        init = EA[start:end]
        for name in floating_inputs:
            with self.subTest(input_name=name):
                self.assertIn("MathIsValidNumber(" + name + ")", init)

    def test_signal_timeframe_must_be_supported(self):
        start = EA.index("int OnInit()")
        end = EA.index("void OnDeinit(", start)
        self.assertIn("PeriodSeconds(InpSignalTimeframe)<=0", EA[start:end])

    def test_risk_sizing_uses_broker_calculated_account_currency_loss(self):
        start = EA.index("double CalculateLots(bool isBuy,double entryPrice,double stopPrice)")
        end = EA.index("bool SessionAllowed()", start)
        sizing = EA[start:end]
        helper_start = EA.index("bool EstimatePreTradeRiskPerLot(")
        helper_end = EA.index("double CalculateLots(", helper_start)
        cost_model = EA[helper_start:helper_end]
        self.assertIn("OrderCalcProfit(orderType,_Symbol,1.0,entryPrice,stopPrice,baseProfit)", cost_model)
        self.assertIn("MathAbs(adverseProfit)", cost_model)
        self.assertIn("return(false)", cost_model)
        self.assertNotIn("SYMBOL_TRADE_TICK_VALUE", cost_model)
        self.assertIn("EstimatePreTradeRiskPerLot(isBuy,entryPrice,stopPrice", sizing)
        self.assertIn("CalculateLots(isBuy,entry,sl)", EA)

    def test_missing_initial_risk_never_uses_tightened_current_stop_as_r_baseline(self):
        self.assertIn("RISK_BASELINE_MISSING", EA)
        self.assertIn("GlobalVariableSet(riskKey,-1.0)", EA)
        self.assertIn("!MathIsValidNumber(risk) || risk<=0.0", EA)
        self.assertNotIn("RISK_BASELINE_RECOVERED", EA)
        self.assertIn("risk=GlobalVariableGet(riskKey)", EA)

    def test_dormant_position_modify_requires_broker_retcode_confirmation(self):
        self.assertIn("modifyRetcode!=TRADE_RETCODE_DONE", EA)
        self.assertIn("SL_MODIFY_NOT_CONFIRMED", EA)
        self.assertNotIn("closeRetcode!=TRADE_RETCODE_DONE", EA)
        self.assertNotIn("POSITION_CLOSE_NOT_CONFIRMED", EA)
        self.assertNotIn("POSITION_CLOSE_REQUEST_ACCEPTED", EA)
        self.assertNotIn("trade.PositionClose(", EA)

    def test_entry_spread_filter_rejects_crossed_quotes(self):
        start = EA.index("bool SpreadAllowed()")
        end = EA.index("int CountOwnPositions()", start)
        spread_filter = EA[start:end]
        self.assertIn("tick.ask<=0.0", spread_filter)
        self.assertIn("tick.bid<=0.0", spread_filter)
        self.assertIn("tick.ask<tick.bid", spread_filter)

    def test_order_send_boundary_rechecks_quote_and_spread(self):
        start = EA.index("bool PlaceEntryUnderLock(bool isBuy,double atr)")
        end = EA.index("bool PlaceEntry(bool isBuy,double atr)", start)
        send_gate = EA[start:end]
        self.assertIn('AuditEvent("QUOTE_INVALID"', send_gate)
        self.assertIn("tick.ask<tick.bid", send_gate)
        self.assertIn("liveSpreadPoints>InpMaxSpreadPoints", send_gate)

    def test_final_order_send_rechecks_shared_pause_daily_lock_and_permissions(self):
        start = EA.index("bool PlaceEntryUnderLock(bool isBuy,double atr)")
        end = EA.index("bool PlaceEntry(bool isBuy,double atr)", start)
        send_gate = EA[start:end]
        self.assertIn("FINAL_PERMISSION_RECHECK_BLOCK", send_gate)
        self.assertIn("GlobalVariableGet(pauseKey)<0.5", send_gate)
        self.assertIn("GlobalVariableGet(dailyLockKey)<0.5", send_gate)
        self.assertIn("!stateHealthy || !dailyStateHealthy", send_gate)
        self.assertIn("TERMINAL_CONNECTED", send_gate)
        self.assertIn("ACCOUNT_TRADE_ALLOWED", send_gate)
        self.assertLess(send_gate.index("FINAL_PERMISSION_RECHECK_BLOCK"),
                        send_gate.index("ok=trade.Buy"))

    def test_volume_precision_is_derived_from_broker_step(self):
        start = EA.index("double NormalizeVolume(double volume)")
        end = EA.index("double CalculateLots(", start)
        normalizer = EA[start:end]
        self.assertIn("scaledStep=step", normalizer)
        self.assertIn("while(precision<8", normalizer)
        self.assertIn("MathRound(scaledStep)", normalizer)
        self.assertNotIn("precision=4", normalizer)

    def test_manual_position_close_is_not_available(self):
        self.assertNotIn("CONFIRM CLOSE (10s)", EA)
        self.assertNotIn("CLOSE_CONFIRM_REQUIRED", EA)
        self.assertNotIn("trade.PositionClose(", EA)
        start = EA.index("void OnChartEvent(")
        handler = EA[start:]
        self.assertIn("MGX_CHART_ACTION_BLOCKED", handler)
        self.assertIn("Manual chart actions are disabled", handler)

    def test_stage_a_build_has_hard_execution_lock(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("runtimeEnabled=MGX_EXECUTION_BUILD_ENABLED &&", EA)
        entry_start = EA.index("bool PlaceEntryUnderLock(")
        entry_end = EA.index("bool PlaceEntry(", entry_start)
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", EA[entry_start:entry_end])
        manage_start = EA.index("void ManagePositions()")
        manage_end = EA.index("void CreateButton(", manage_start)
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", EA[manage_start:manage_end])
        event_start = EA.index("void OnChartEvent(")
        event = EA[event_start:]
        self.assertIn("MGX_CHART_ACTION_BLOCKED", event)
        self.assertNotIn("trade.PositionClose(", event)
        self.assertNotIn("trade.Buy(", event)
        self.assertNotIn("trade.Sell(", event)
        self.assertIn("EXECUTION_BUILD_LOCKED", EA)
        self.assertIn("MGX_EXECUTION_BUILD_ENABLED && stateHealthy", EA)
        self.assertIn('"EXECUTION LOCKED"', EA)
        self.assertIn('"POSITION ACTIONS LOCKED"', EA)

    def test_every_trade_mutation_is_locked_and_unreachable_from_event_loop(self):
        self.assertEqual(EA.count("trade.Buy("), 1)
        self.assertEqual(EA.count("trade.Sell("), 1)
        self.assertEqual(EA.count("trade.PositionModify("), 1)
        self.assertEqual(EA.count("trade.OrderDelete("), 1)
        self.assertEqual(EA.count("trade.PositionClose("), 0)

        entry_start = EA.index("bool PlaceEntryUnderLock(")
        entry_end = EA.index("bool PlaceEntry(", entry_start)
        entry = EA[entry_start:entry_end]
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", entry)
        self.assertLess(entry.index("if(!MGX_EXECUTION_BUILD_ENABLED)"), entry.index("trade.Buy("))
        self.assertLess(entry.index("if(!MGX_EXECUTION_BUILD_ENABLED)"), entry.index("trade.Sell("))

        manage_start = EA.index("void ManagePositions()")
        manage_end = EA.index("void CreateButton(", manage_start)
        manage = EA[manage_start:manage_end]
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", manage)
        self.assertLess(manage.index("if(!MGX_EXECUTION_BUILD_ENABLED)"), manage.index("trade.PositionModify("))

        cancel_start = EA.index("void RequestPartialFillResidualCancel(")
        cancel_end = EA.index("void ProcessResidualOrderDelete(", cancel_start)
        cancel = EA[cancel_start:cancel_end]
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED || !runtimeEnabled)", cancel)
        self.assertLess(cancel.index("if(!MGX_EXECUTION_BUILD_ENABLED || !runtimeEnabled)"),
                        cancel.index("trade.OrderDelete("))

        tick_start = EA.index("void OnTick()")
        tick_end = EA.index("//| Persist idempotent raw deal evidence before risk-state handling.", tick_start)
        tick = EA[tick_start:tick_end]
        for forbidden in ("ManagePositions();", "GetSignal(", "PlaceEntry(", "IsNewBar()"):
            self.assertNotIn(forbidden, tick)
        self.assertIn("MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED", tick)

    def test_no_martingale_grid_or_remote_runtime(self):
        self.assertNotRegex(EA.lower(), r"martingale|grid.?recovery|lot.?multiplier")
        self.assertNotRegex(EA.lower(), r"https?://|webrequest\s*\(|socketcreate\s*\(")

    def test_position_scope_uses_symbol_and_magic(self):
        self.assertIn("POSITION_SYMBOL", EA)
        self.assertIn("POSITION_MAGIC", EA)
        self.assertIn("InpManageOnlyThisMagic", EA)

    def test_break_even_trailing_controls_are_dormant_without_mgx_command_channel(self):
        self.assertIn("InpUseBreakEven", EA)
        self.assertIn("InpUseTrailingStop", EA)
        self.assertIn("void ManagePositions()", EA)
        start = EA.index("void OnTick()")
        end = EA.index("//| Persist idempotent raw deal evidence before risk-state handling.", start)
        tick = EA[start:end]
        self.assertNotIn("ManagePositions();", tick)
        self.assertNotIn("trade.PositionClose(", EA)
        self.assertIn("MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED", tick)

    def test_broker_partial_fills_are_not_misclassified_as_rejections(self):
        self.assertIn("TRADE_RETCODE_DONE_PARTIAL", EA)

    def test_no_unintended_undeclared_reward_risk_identifier(self):
        declared = set(re.findall(r"\binput\s+\w+\s+(Inp\w+)\s*=", EA))
        used = set(re.findall(r"\b(Inp\w+)\b", EA))
        self.assertIn("InpRewardRiskRatio", declared)
        self.assertNotIn("InpRewardRisk", used)


    def test_daily_state_rejects_future_or_malformed_day_before_rollover(self):
        helper_start = EA.index("bool IsValidRiskDayValue(")
        helper_end = EA.index("bool IsValidDailyLockValue(", helper_start)
        day_validator = EA[helper_start:helper_end]
        ensure_start = EA.index("bool EnsureDailyState(")
        ensure_end = EA.index("bool SaveRiskState()", ensure_start)
        ensure = EA[ensure_start:ensure_end]
        self.assertIn("MathFloor(value)!=value", day_validator)
        self.assertIn("month<1 || month>12 || day<1 || day>31", day_validator)
        self.assertIn("(int)storedDayValue>today", ensure)
        self.assertIn("IsValidRiskDayValue(storedDayValue)", ensure)

    def test_daily_state_never_rebuilds_partial_existing_state(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        ensure = EA[start:end]
        self.assertIn("!hasDayEqKey || !hasPeakKey || !hasDailyLockKey", ensure)
        self.assertIn("else if(hasDayEqKey || hasPeakKey || hasDailyLockKey)", ensure)
        self.assertIn("Partial state without a day marker is ambiguous", ensure)

    def test_daily_lock_value_must_be_finite_and_exact_zero_or_one(self):
        start = EA.index("bool IsValidDailyLockValue(")
        end = EA.index("bool EnsureDailyState(", start)
        validator = EA[start:end]
        self.assertIn("MathIsValidNumber(value)", validator)
        self.assertIn("(value==0.0 || value==1.0)", validator)
        ensure_start = EA.index("bool EnsureDailyState(")
        ensure_end = EA.index("bool SaveRiskState()", ensure_start)
        self.assertIn("!IsValidDailyLockValue(storedLock)", EA[ensure_start:ensure_end])

    def test_snapshot_writer_rejects_invalid_day_equity_peak_and_lock(self):
        start = EA.index("bool WriteRiskSnapshotUnlocked()")
        end = EA.index("bool LoadOrMigrateRiskSnapshot()", start)
        writer = EA[start:end]
        for token in (
            "IsValidRiskDayValue(savedDayValue)",
            "MathIsValidNumber(savedDayEquity)",
            "MathIsValidNumber(savedPeak)",
            "IsValidDailyLockValue(savedLockValue)",
        ):
            self.assertIn(token, writer)

    def test_daily_rollover_is_forward_only_and_preserves_peak(self):
        start = EA.index("bool EnsureDailyState(")
        end = EA.index("bool SaveRiskState()", start)
        ensure = EA[start:end]
        self.assertIn("Forward-only rollover", ensure)
        self.assertIn("GlobalVariableSet(dayKey,(double)today)", ensure)
        self.assertIn("GlobalVariableSet(peakKey,equity)", ensure)


    def test_v3_snapshot_persists_separate_lifetime_drawdown_lock(self):
        start = EA.index("bool WriteRiskSnapshotUnlocked()")
        end = EA.index("bool LoadOrMigrateRiskSnapshot()", start)
        writer = EA[start:end]
        for token in (
            "MGX_RISK_STATE_V3",
            "GlobalVariableCheck(drawdownLockKey)",
            "IsValidDailyLockValue(savedDrawdownLockValue)",
            "savedDrawdownLock ? \"1\" : \"0\"",
        ):
            self.assertIn(token, writer)

    def test_v1_active_lock_migrates_conservatively_to_lifetime_drawdown_lock(self):
        start = EA.index("bool ReadRiskSnapshotUnlocked(")
        end = EA.index("bool WriteRiskSnapshotUnlocked()", start)
        reader = EA[start:end]
        self.assertIn('version=="MGX_RISK_STATE_V1"', reader)
        self.assertIn('version=="MGX_RISK_STATE_V2"', reader)
        self.assertIn('version=="MGX_RISK_STATE_V3"', reader)
        self.assertIn("savedDrawdownLock=savedDailyLock", reader)
        self.assertIn("legacyFormat", reader)

    def test_new_risk_snapshots_use_sha256_and_preserve_legacy_read_compatibility(self):
        checksum_start = EA.index("string RiskStateChecksum(")
        checksum_end = EA.index("bool ReadRiskSnapshotUnlocked(", checksum_start)
        checksum = EA[checksum_start:checksum_end]
        self.assertIn("CryptEncode(CRYPT_HASH_SHA256,data,key,digest)", checksum)
        self.assertIn("encoded!=32", checksum)
        reader_start = EA.index("bool ReadRiskSnapshotUnlocked(")
        reader_end = EA.index("bool WriteRiskSnapshotUnlocked()", reader_start)
        reader = EA[reader_start:reader_end]
        self.assertIn('version=="MGX_RISK_STATE_V3"', reader)
        self.assertIn("LegacyRiskStateChecksum(payload)", reader)
        writer_start = EA.index("bool WriteRiskSnapshotUnlocked()")
        writer_end = EA.index("bool LoadOrMigrateRiskSnapshot()", writer_start)
        writer = EA[writer_start:writer_end]
        self.assertIn('MGX_RISK_STATE_V3', writer)
        self.assertIn('if(checksum=="")', writer)

    def test_lifetime_drawdown_lock_is_latched_and_never_cleared_on_daily_rollover(self):
        refresh_start = EA.index("void RefreshRiskState()")
        refresh_end = EA.index("bool IsNewBar()", refresh_start)
        refresh = EA[refresh_start:refresh_end]
        self.assertIn("GlobalVariableSetOnCondition(drawdownLockKey,1.0,0.0)", refresh)
        self.assertIn("permanent lock persisted", refresh)
        rollover_start = EA.index("bool EnsureDailyState(")
        rollover_end = EA.index("bool SaveRiskState()", rollover_start)
        rollover = EA[rollover_start:rollover_end]
        self.assertNotIn("GlobalVariableSet(drawdownLockKey,0.0)", rollover)

    def test_lifetime_drawdown_lock_blocks_every_new_entry_path(self):
        tick_start = EA.index("void OnTick()")
        tick_end = EA.index("void OnTradeTransaction(", tick_start)
        tick = EA[tick_start:tick_end]
        send_start = EA.index("bool PlaceEntryUnderLock(")
        send_end = EA.index("bool PlaceEntry(", send_start)
        send = EA[send_start:send_end]
        entry_start = EA.index("bool PlaceEntry(")
        entry_end = EA.index("void ManagePositions()", entry_start)
        entry = EA[entry_start:entry_end]
        self.assertIn("equityDrawdownLock", tick)
        self.assertIn("finalDrawdownClear", send)
        self.assertIn("GlobalVariableGet(drawdownLockKey)<0.5", entry)

    def test_missing_drawdown_lock_cache_forces_durable_reload(self):
        start = EA.index("void RefreshRiskState()")
        end = EA.index("bool IsNewBar()", start)
        refresh = EA[start:end]
        self.assertIn("GlobalVariableCheck(drawdownLockKey)", refresh[:refresh.index("if(!durableStateLoaded")])

    def test_oninit_allows_netting_and_exchange_read_only_telemetry(self):
        start = EA.index("int OnInit()")
        end = EA.index("void OnDeinit(", start)
        init = EA[start:end]
        self.assertIn("AccountInfoInteger(ACCOUNT_MARGIN_MODE)", init)
        self.assertIn("accountMarginModelValidated=(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", init)
        self.assertIn("Netting margin model detected; read-only account telemetry only", init)
        self.assertIn("Exchange margin model detected; read-only account telemetry only", init)
        self.assertIn("else if(!accountMarginModelValidated)", init)
        margin_start = init.index("long marginMode=AccountInfoInteger(ACCOUNT_MARGIN_MODE);")
        margin_end = init.index("// Classify the MT5 trade mode.", margin_start)
        margin_handling = init[margin_start:margin_end]
        self.assertNotIn("return(INIT_FAILED)", margin_handling)
        self.assertIn("accountMarginModelValidated=(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", margin_handling)
        self.assertIn("read-only account telemetry only", margin_handling)
        # Initialization may still fail for missing identity, invalid indicators,
        # or an unavailable durable journal; that is independent of margin model.


    def test_normalize_volume_rejects_nonfinite_inputs_and_broker_specs(self):
        start = EA.index("double NormalizeVolume(")
        end = EA.index("double CalculateLots(", start)
        normalize = EA[start:end]
        for token in (
            "MathIsValidNumber(volume)",
            "MathIsValidNumber(minVol)",
            "MathIsValidNumber(rawMaxVol)",
            "MathIsValidNumber(InpMaxLots)",
            "MathIsValidNumber(step)",
            "MathIsValidNumber(maxVol)",
        ):
            self.assertIn(token, normalize)

    def test_calculate_lots_rejects_nonfinite_equity_and_loss_values(self):
        start = EA.index("double CalculateLots(")
        end = EA.index("bool SessionAllowed(", start)
        calculate = EA[start:end]
        for token in (
            "MathIsValidNumber(equity)",
            "MathIsValidNumber(riskCash)",
            "MathIsValidNumber(lossPerLot)",
            "MathIsValidNumber(requestedLots)",
        ):
            self.assertIn(token, calculate)
        helper_start = EA.index("bool EstimatePreTradeRiskPerLot(")
        helper_end = EA.index("double CalculateLots(", helper_start)
        cost_model = EA[helper_start:helper_end]
        self.assertIn("MathIsValidNumber(adverseProfit)", cost_model)
        self.assertIn("MathIsValidNumber(baseProfit)", cost_model)

    def test_free_margin_guard_rejects_nonfinite_margin_and_account_values(self):
        start = EA.index("bool FreeMarginAllowed(")
        end = EA.index("bool GetSignal(", start)
        margin = EA[start:end]
        for token in (
            "MathIsValidNumber(lots)",
            "MathIsValidNumber(price)",
            "MathIsValidNumber(required)",
            "MathIsValidNumber(freeMargin)",
            "MathIsValidNumber(equity)",
            "MathIsValidNumber(requiredReserve)",
        ):
            self.assertIn(token, margin)

    def test_order_send_requires_valid_normalized_stop_and_target_prices(self):
        start = EA.index("bool PlaceEntryUnderLock(")
        end = EA.index("bool PlaceEntry(", start)
        send = EA[start:end]
        self.assertIn("MathIsValidNumber(atr)", send)
        self.assertIn("MathIsValidNumber(stopDistance)", send)
        self.assertIn("MathIsValidNumber(sl)", send)
        self.assertIn("MathIsValidNumber(tp)", send)
        self.assertIn("NORMALIZED_PRICE_INVALID", send)

    def test_price_normalization_rejects_invalid_price_and_tick_size(self):
        start = EA.index("double NormalizePrice(")
        end = EA.index("double NormalizeVolume(", start)
        normalize = EA[start:end]
        self.assertIn("MathIsValidNumber(price)", normalize)
        self.assertIn("MathIsValidNumber(tickSize)", normalize)
        self.assertIn("MathIsValidNumber(normalized)", normalize)


    def test_aggregate_risk_guard_rejects_nonfinite_values(self):
        start = EA.index("bool AggregateOpenRiskAllowed(")
        end = EA.index("bool FreeMarginAllowed(", start)
        aggregate = EA[start:end]
        for token in (
            "MathIsValidNumber(equity)",
            "MathIsValidNumber(additionalRiskCash)",
            "MathIsValidNumber(estimatedProfit)",
            "MathIsValidNumber(totalRiskCash)",
            "MathIsValidNumber(riskPercent)",
        ):
            self.assertIn(token, aggregate)


    def test_trade_transaction_filters_to_matching_magic_and_chart_symbol(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        handler = EA[start:end]
        self.assertIn("trans.type!=TRADE_TRANSACTION_DEAL_ADD", handler)
        self.assertIn("!HistoryDealSelect(trans.deal)", handler)
        self.assertIn("DEAL_MAGIC", handler)
        self.assertIn("dealSymbol!=_Symbol", handler)

    def test_only_opening_deals_can_seed_initial_position_risk(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        handler = EA[start:end]
        self.assertIn("(entryType==DEAL_ENTRY_IN || entryType==DEAL_ENTRY_INOUT)", handler)
        self.assertIn("trans.position>0 && PositionSelectByTicket(trans.position)", handler)
        self.assertIn("GlobalVariableCheck(riskKey)", handler)
        self.assertIn("GlobalVariableSet(riskKey,initialRisk)", handler)
        risk_section_start = handler.index("// Only an opening/in-out deal may establish a missing initial-risk baseline.")
        risk_handler = handler[risk_section_start:]
        self.assertNotIn("DEAL_ENTRY_OUT", risk_handler)
        self.assertNotIn("DEAL_ENTRY_OUT_BY", risk_handler)
        self.assertIn("FindIntentByPositionIdentifier", handler)
        self.assertIn("DEAL_CORRELATED_BY_POSITION", handler)

    def test_missing_initial_risk_is_persisted_as_fail_closed_sentinel(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        handler = EA[start:end]
        self.assertIn("GlobalVariableSet(riskKey,-1.0)", handler)
        manage_start = EA.index("void ManagePositions()")
        manage_end = EA.index("void OnTick()", manage_start)
        manage = EA[manage_start:manage_end]
        self.assertIn("RISK_BASELINE_MISSING", manage)
        self.assertIn("!MathIsValidNumber(risk) || risk<=0.0", manage)
        self.assertIn("R-based management skipped", manage)


    def test_missing_or_invalid_position_risk_baseline_blocks_new_entries(self):
        manage_start = EA.index("void ManagePositions()")
        manage_end = EA.index("void OnTick()", manage_start)
        manage = EA[manage_start:manage_end]
        self.assertIn('stateHealthy=false;', manage)
        self.assertIn('RISK_BASELINE_MISSING', manage)
        self.assertIn('new entries disabled', manage)
        self.assertIn('!MathIsValidNumber(risk) || risk<=0.0', manage)
        tick_start = EA.index("void OnTick()")
        tick_end = EA.index("void OnTradeTransaction(", tick_start)
        tick = EA[tick_start:tick_end]
        self.assertIn('if(!stateHealthy || !dailyStateHealthy', tick)

    def test_unavailable_accepted_deal_history_marks_state_unhealthy(self):
        start = EA.index("void StoreInitialRiskForDeal(")
        end = EA.index("int DayKey(", start)
        helper = EA[start:end]
        self.assertIn("dealTicket==0", helper)
        self.assertIn("!HistoryDealSelect(dealTicket)", helper)
        self.assertIn("stateHealthy=false", helper)
        self.assertIn('AuditEvent("DEAL_HISTORY_UNAVAILABLE"', helper)

    def test_unavailable_trade_event_history_is_symbol_scoped_and_fail_closed(self):
        start = EA.index("void OnTradeTransaction(")
        end = EA.index("void OnChartEvent(", start)
        handler = EA[start:end]
        self.assertIn("trans.symbol!=_Symbol", handler)
        self.assertIn("!HistoryDealSelect(trans.deal)", handler)
        self.assertIn("stateHealthy=false", handler)
        self.assertIn('AuditEvent("DEAL_HISTORY_UNAVAILABLE"', handler)



    def test_unknown_order_restart_reconciliation_uses_correlation_and_never_auto_clears(self):
        self.assertIn('string BuildOrderIntentComment(const datetime intentBar)', EA)
        self.assertIn('return("MGX"+(string)((long)intentBar));', EA)
        self.assertIn('ReconcileUnknownOrderEvidence()', EA)
        self.assertIn('ORDER_RECONCILIATION_EVIDENCE', EA)
        self.assertIn('ORDER_RECONCILIATION_NO_MATCH', EA)
        self.assertIn('ORDER_RECONCILIATION_HISTORY_UNAVAILABLE', EA)
        self.assertIn('HistorySelect(fromTime,toTime)', EA)
        self.assertIn('HistoryOrderGetString(ticket,ORDER_COMMENT)==token', EA)
        self.assertIn('HistoryDealGetString(ticket,DEAL_COMMENT)==token', EA)
        self.assertIn('PositionGetString(POSITION_COMMENT)==token', EA)
        self.assertIn('OrderGetString(ORDER_COMMENT)==token', EA)
        self.assertIn('latch retained', EA)
        self.assertIn('stateHealthy=false;', EA)
        self.assertIn('intentComment);', EA)

    def test_ambiguous_order_outcomes_persist_lock_and_block_retries(self):
        self.assertIn('return(StateKey("ORDER_OUTCOME_UNKNOWN"));', EA)
        self.assertIn("bool IsDefinitiveOrderRejection(const uint retcode)", EA)
        self.assertIn("TRADE_RETCODE_REQUOTE", EA)
        self.assertIn("TRADE_RETCODE_PRICE_CHANGED", EA)
        self.assertIn("TRADE_RETCODE_DONE_PARTIAL", EA)
        self.assertIn("TRADE_RETCODE_PLACED", EA)
        self.assertIn("ORDER_OUTCOME_UNKNOWN_RECOVERED", EA)
        self.assertIn("ORDER_OUTCOME_UNKNOWN_BLOCK", EA)
        self.assertIn("ORDER_OUTCOME_UNKNOWN", EA)
        self.assertIn("GlobalVariableSet(unknownOrderKey,(double)TimeCurrent())", EA)
        self.assertIn("no automatic retry", EA)
        self.assertIn("IsDefinitiveOrderRejection(retcode)", EA)


    def test_total_position_limit_is_account_wide_but_management_is_magic_scoped(self):
        self.assertIn("InpMaxTotalPositions=3;          // Across symbols, this EA's Magic Number", EA)
        count_start = EA.index("int CountAccountPositions()")
        count_end = EA.index("int CountTodayEntries()", count_start)
        self.assertIn("PositionsTotal()", EA[count_start:count_end])
        self.assertIn("POSITION_MAGIC", EA[count_start:count_end])
        self.assertIn("!=InpMagicNumber", EA[count_start:count_end])
        manage_start = EA.index("void ManagePositions()")
        manage_end = EA.index("void OnTick()", manage_start)
        self.assertIn("InpManageOnlyThisMagic", EA[manage_start:manage_end])

    def test_demo_gate_tracker_records_exact_ci_evidence_and_unrun_terminal_gates(self):
        tracker = Path("mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md").read_text(encoding="utf-8")
        self.assertIn("328689e34e9f08a0a7cd5634d835623264a082a0", tracker)
        self.assertIn("48208540029", tracker)
        self.assertIn("48208540165", tracker)
        self.assertIn("NOT RUN — Windows terminal required", tracker)
        self.assertIn("NOT DEMO-VALIDATED", tracker)
        self.assertIn("MQL5 now has a local append-only intent/outcome journal", tracker)
        self.assertIn("unkeyed checksum", tracker)

    def test_mql5_order_lifecycle_journal_is_wired_before_submission_and_fails_closed(self):
        journal = Path("mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")
        self.assertIn('#include "MGX_Order_Lifecycle.mqh"', EA)
        self.assertIn('mgxOrderLifecycle.Open(', EA)
        self.assertIn('mgxOrderLifecycle.RecordIntent(', EA)
        self.assertLess(EA.index('mgxOrderLifecycle.RecordIntent('), EA.index('trade.Buy('))
        self.assertLess(EA.index('mgxOrderLifecycle.RecordIntent('), EA.index('trade.Sell('))
        self.assertIn('mgxOrderLifecycle.Transition(lifecycleIntentId,"SUBMISSION_UNKNOWN"', EA)
        self.assertIn('mgxOrderLifecycle.RecordReconciliationEvidence(', EA)
        self.assertIn('FileFlush(handle)', journal)
        self.assertIn('FileSeek(handle,0,SEEK_SET)', journal)
        self.assertIn('accountValue==m_account', journal)
        self.assertIn('serverValue==m_server', journal)
        self.assertIn('previousHash==m_head_hash', journal)
        self.assertIn('calculatedHash==savedHash', journal)
        self.assertIn('m_locked=true', journal)
        self.assertIn('GetMicrosecondCount()', journal)
        self.assertIn('#define MGX_EXECUTION_BUILD_ENABLED false', EA)
        self.assertIn('InpStartEnabled=false', EA)
        self.assertIn('InpAllowNewEntries=false', EA)

    def test_interrupted_intent_recovery_uses_saved_correlation_and_keeps_lock(self):
        journal = Path("mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")
        self.assertIn("UnresolvedCorrelation(void)", journal)
        self.assertIn('to=="RECONCILIATION_MATCHED"', journal)
        self.assertIn("mgxOrderLifecycle.Locked()", EA)
        self.assertIn("StringSubstr(recoveredCorrelation,3)", EA)
        self.assertIn('GlobalVariableSet(unknownOrderKey,(double)TimeCurrent())', EA)
        self.assertIn("Never clear the latch automatically", EA)


    def test_single_ea_has_four_account_profiles_with_demo_default(self):
        self.assertIn("enum ENUM_MGX_ACCOUNT_PROFILE", EA)
        self.assertIn("MGX_PROFILE_DEMO=0", EA)
        self.assertIn("MGX_PROFILE_PROP_CHALLENGE=1", EA)
        self.assertIn("MGX_PROFILE_PROP_FUNDED=2", EA)
        self.assertIn("MGX_PROFILE_PERSONAL_REAL=3", EA)
        self.assertIn("InpAccountProfile=MGX_PROFILE_DEMO", EA)
        self.assertEqual(len(re.findall(r"^#property\s+version", EA, re.MULTILINE)), 1)

    def test_mt5_trade_mode_is_detected_and_unknown_mode_fails_closed(self):
        self.assertIn("AccountInfoInteger(ACCOUNT_TRADE_MODE)", EA)
        self.assertIn("ResetLastError()", EA)
        self.assertIn("GetLastError()", EA)
        self.assertIn("ACCOUNT_TRADE_MODE_DEMO", EA)
        self.assertIn("ACCOUNT_TRADE_MODE_CONTEST", EA)
        self.assertIn("ACCOUNT_TRADE_MODE_REAL", EA)
        self.assertIn("accountTradeModeError!=0", EA)
        self.assertIn("ACCOUNT_TRADE_MODE unavailable or unknown", EA)

    def test_non_demo_profiles_and_non_demo_accounts_cannot_enable_entries(self):
        self.assertIn("InpAccountProfile!=MGX_PROFILE_DEMO", EA)
        self.assertIn("selected non-DEMO account profile is BLOCKED", EA)
        self.assertIn("DEMO profile requires ACCOUNT_TRADE_MODE_DEMO", EA)
        self.assertIn("accountProfileAllowsValidation=false", EA)
        self.assertIn("!accountProfileAllowsValidation", EA)
        self.assertIn("accountProfileAllowsValidation && runtimeEnabled", EA)

    def test_broker_metadata_is_read_locally_without_claiming_prop_firm_identity(self):
        self.assertIn("AccountInfoString(ACCOUNT_COMPANY)", EA)
        self.assertIn("AccountInfoString(ACCOUNT_SERVER)", EA)
        self.assertIn("MT5 broker metadata only (not verified prop-firm identity)", EA)
        self.assertIn("prop-firm identity remains unverified", EA)

    def test_only_hedging_has_validated_account_model_and_execution_locks_remain(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("InpStartEnabled=false", EA)
        self.assertIn("InpAllowNewEntries=false", EA)
        self.assertIn("accountMarginModelValidated=(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", EA)
        self.assertIn("else if(!accountMarginModelValidated)", EA)
        self.assertIn("Netting margin model detected; read-only account telemetry only", EA)
        self.assertIn("Exchange margin model detected; read-only account telemetry only", EA)

    def test_ea_event_loop_cannot_originate_strategy_or_manage_positions_without_mgx_command_channel(self):
        start = EA.index("void OnTick()")
        end = EA.index("//| Persist idempotent raw deal evidence before risk-state handling.", start)
        tick = EA[start:end]
        self.assertIn("MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED", tick)
        self.assertIn("No authenticated MGX command channel is available", tick)
        self.assertIn("Fail closed", tick)
        self.assertNotIn("ManagePositions();", tick)
        self.assertNotIn("GetSignal(", tick)
        self.assertNotIn("PlaceEntry(", tick)
        self.assertNotIn("IsNewBar()", tick)
        self.assertIn("bool mgxCommandChannelWarningReported=false;", EA)

    def test_chart_controls_cannot_submit_manual_trade_actions(self):
        start = EA.index("void OnChartEvent(")
        handler = EA[start:]
        self.assertIn("MGX_CHART_ACTION_BLOCKED", handler)
        self.assertIn("Manual chart actions are disabled", handler)
        self.assertIn("GlobalVariableSet(pauseKey,1.0)", handler)
        self.assertNotIn("trade.PositionClose(", handler)
        self.assertNotIn("trade.Buy(", handler)
        self.assertNotIn("trade.Sell(", handler)
        self.assertNotIn("runtimeEnabled=!runtimeEnabled", handler)


    def test_control_center_exposes_all_read_only_mgx_navigation_pages(self):
        for token in (
            "MGX_PAGE_DASH", "MGX_PAGE_TECH", "MGX_PAGE_FUND",
            "MGX_PAGE_SCAN", "MGX_PAGE_COUNCIL", "MGX_PAGE_RISK",
            "MGX_PAGE_POS", "MGX_PAGE_LOG",
            "CreatePanelNavButton(page)", "mgxPanelPage=page",
        ):
            self.assertIn(token, EA)

    def test_control_center_never_claims_unavailable_mgx_services_are_connected(self):
        for token in (
            "MGX CORE LINK: DISCONNECTED / NOT IMPLEMENTED",
            "Technical engines: NOT CONNECTED",
            "Fundamental & news engines: NOT CONNECTED",
            "GFIMAC / MIEDS scanner: NOT CONNECTED",
            "Decision councils and agents: NOT CONNECTED",
            "EA / MGX synchronization: NOT IMPLEMENTED",
        ):
            self.assertIn(token, EA)

    def test_control_center_keeps_trade_actions_locked_and_labels_account_model_support(self):
        self.assertIn('ObjectSetString(0,buttonToggle,OBJPROP_TEXT,"EXECUTION LOCKED")', EA)
        self.assertIn('ObjectSetString(0,buttonClose,OBJPROP_TEXT,"POSITION ACTIONS LOCKED")', EA)
        self.assertIn("HEDGING ONLY CURRENTLY VALIDATED; NETTING / EXCHANGE BLOCKED", EA)
        self.assertIn("MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("InpStartEnabled=false", EA)
        self.assertIn("InpAllowNewEntries=false", EA)


    def test_netting_and_exchange_accounts_can_initialize_read_only_but_not_validate_execution(self):
        self.assertIn("accountMarginModelValidated=(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", EA)
        self.assertIn("Netting margin model detected; read-only account telemetry only", EA)
        self.assertIn("Exchange margin model detected; read-only account telemetry only", EA)
        self.assertIn("else if(!accountMarginModelValidated)", EA)
        self.assertNotIn("this build requires a retail hedging account; netting/exchange modes are blocked", EA)
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("input bool               InpStartEnabled=false", EA)
        self.assertIn("input bool               InpAllowNewEntries=false", EA)

    def test_dormant_legacy_trade_helpers_are_individually_compile_locked(self):
        start = EA.index("bool PlaceEntryUnderLock(")
        end = EA.index("bool PlaceEntry(", start)
        submit = EA[start:end]
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", submit)
        self.assertIn('"EXECUTION_BUILD_LOCKED"', submit)

        start = EA.index("void ManagePositions()")
        end = EA.index("//+------------------------------------------------------------------+", start)
        manage = EA[start:end]
        self.assertIn("if(!MGX_EXECUTION_BUILD_ENABLED)", manage)
        self.assertIn("return; // Stage A must not modify or close broker positions.", manage)

    def test_on_tick_is_a_terminal_noop_after_core_channel_diagnostic(self):
        start = EA.index("void OnTick()")
        end = EA.index("//| Persist idempotent raw deal evidence before risk-state handling.", start)
        tick = EA[start:end]
        self.assertTrue(tick.rstrip().endswith("return;\n  }\n//+------------------------------------------------------------------+"))
        for forbidden in ("GetSignal(", "PlaceEntry(", "ManagePositions(", "trade.Buy(", "trade.Sell("):
            self.assertNotIn(forbidden, tick)


if __name__ == "__main__":
    unittest.main()
