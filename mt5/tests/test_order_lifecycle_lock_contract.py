from pathlib import Path
import unittest

JOURNAL = Path("mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")
EA = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")


class OrderLifecycleLockContractTests(unittest.TestCase):
    def test_filled_is_not_terminal_while_position_may_remain_open(self):
        start = JOURNAL.index("bool IsTerminal(const string state)")
        end = JOURNAL.index("void RefreshLock(void)", start)
        terminal = JOURNAL[start:end]
        self.assertIn('state=="REJECTED_FINAL"', terminal)
        self.assertIn('state=="CANCELLED_ZERO"', terminal)
        self.assertIn('state=="CLOSED"', terminal)
        self.assertNotIn('state=="FILLED"', terminal)

    def test_filled_can_only_leave_unresolved_path_via_close_or_conflict(self):
        start = JOURNAL.index('if(from=="RECONCILIATION_MATCHED" || from=="FILLED"')
        end = JOURNAL.index('if(from=="CONFLICT")', start)
        transitions = JOURNAL[start:end]
        self.assertIn('to=="CLOSED"', transitions)
        self.assertIn('to=="CONFLICT"', transitions)
        self.assertNotIn('to=="REJECTED_FINAL"', transitions)

    def test_execution_remains_disabled_in_ea(self):
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", EA)
        self.assertIn("InpStartEnabled=false", EA)
        self.assertIn("InpAllowNewEntries=false", EA)

    def test_trade_callback_persists_idempotent_deal_position_evidence(self):
        self.assertIn("bool PersistDealEvidence(", EA)
        self.assertIn("DEAL_POSITION_ID", EA)
        self.assertIn("MGX_DEAL_EVIDENCE_%I64d_%I64u_%s.csv", EA)
        self.assertIn("savedDeal", EA)
        self.assertIn("return(identical); // Exact replay is idempotent", EA)
        self.assertIn('string previousHash="GENESIS"', EA)
        self.assertIn("RiskStateChecksum(payload)", EA)
        self.assertIn("savedPreviousHash!=previousHash", EA)
        self.assertIn("calculatedHash!=savedHash", EA)
        self.assertIn("HistoryOrderSelect(trans.order)", EA)
        self.assertIn("DEAL_CORRELATED_BY_ORDER", EA)
        callback = EA[EA.index("void OnTradeTransaction("):]
        self.assertIn("PersistDealEvidence(trans.deal,trans.order,positionIdentifier", callback)
        self.assertIn("DEAL_INTENT_UNMAPPED", callback)
        self.assertIn("stateHealthy=false", callback)

    def test_final_order_permission_boundary_rechecks_risk_and_margin(self):
        start = EA.index("bool finalPauseClear=")
        end = EA.index("string lifecycleIntentId=", start)
        final_gate = EA[start:end]
        self.assertIn("AggregateOpenRiskAllowed(projectedRisk)", final_gate)
        self.assertIn("MqlTick finalTick;", final_gate)
        self.assertIn("SymbolInfoTick(_Symbol,finalTick)", final_gate)
        self.assertIn("finalTick.bid==tick.bid", final_gate)
        self.assertIn("finalTick.ask==tick.ask", final_gate)
        self.assertIn("finalTick.time_msc>=tick.time_msc", final_gate)
        self.assertIn("bool finalMarginClear=finalQuoteClear", final_gate)
        self.assertIn("FreeMarginAllowed(orderType,lots,entry)", final_gate)
        self.assertIn("!finalQuoteClear", final_gate)
        self.assertIn("!finalAggregateRiskClear", final_gate)
        self.assertIn("!finalMarginClear", final_gate)

    def test_partial_fill_uses_unique_deal_ledger_and_cumulative_volume(self):
        self.assertIn("bool ReadCumulativeIntentFill(", EA)
        self.assertIn("savedIntent==intentId", EA)
        self.assertIn("entry==(long)DEAL_ENTRY_IN", EA)
        self.assertIn("entry==(long)DEAL_ENTRY_INOUT", EA)
        self.assertIn("DEAL_ENTRY_INOUT_REQUIRES_RECONCILIATION", EA)
        self.assertIn("RecordFillProgress(lifecycleIntentId,cumulativeFill", EA)
        self.assertIn("bool RecordFillProgress(", JOURNAL)
        self.assertIn('string event=complete ? "FILLED" :', JOURNAL)
        self.assertIn('m_items[index].state=="CANCELLED_PARTIAL"', JOURNAL)
        self.assertIn('to=="PARTIALLY_FILLED" || to=="FILLED"', JOURNAL)
        self.assertIn("cumulative>requested+tolerance", JOURNAL)
        duplicate_start = JOURNAL.index("if(MathAbs(cumulative-previous)<=tolerance)")
        duplicate_end = JOURNAL.index("bool complete=", duplicate_start)
        duplicate = JOURNAL[duplicate_start:duplicate_end]
        self.assertIn("order_ticket!=m_items[index].order_ticket", duplicate)
        self.assertIn("deal_ticket!=m_items[index].deal_ticket", duplicate)
        self.assertIn("return(false)", duplicate)
        self.assertIn("return(true)", duplicate)

    def test_closed_requires_hedging_position_history_and_zero_live_exposure(self):
        self.assertIn("bool ProveIntentPositionsClosed(const string intentId)", EA)
        self.assertIn("HistorySelectByPosition(positionId)", EA)
        self.assertIn("POSITION_IDENTIFIER)==positionId", EA)
        self.assertIn("ORDER_MAGIC)==InpMagicNumber", EA)
        self.assertIn("DEAL_ENTRY_OUT_BY", EA)
        self.assertIn("DEAL_ENTRY_INOUT", EA)
        self.assertIn("MathAbs(opened-closed)>tolerance", EA)
        self.assertIn('Transition(intentId,"CLOSED"', EA)
        self.assertIn("POSITION_CLOSE_NOT_PROVEN", EA)


    def test_partial_fill_residual_order_cancellation_is_journaled_and_confirmed(self):
        self.assertIn("void RequestPartialFillResidualCancel(", EA)
        self.assertIn('Transition(intentId,"CANCEL_PENDING"', EA)
        self.assertIn("trade.OrderDelete(orderTicket)", EA)
        self.assertIn("TRADE_TRANSACTION_ORDER_DELETE", EA)
        self.assertIn("ORDER_STATE_CANCELED", EA)
        self.assertIn('Transition(intentId,"CANCELLED_PARTIAL"', EA)
        self.assertIn("FindByOrderTicket", JOURNAL)
        self.assertIn("RequestedVolume", JOURNAL)
        self.assertIn("if(!runtimeEnabled", EA)

    def test_manual_close_can_only_map_through_unique_validated_position_id(self):
        self.assertIn("string FindIntentByPositionIdentifier(", EA)
        self.assertIn("savedPreviousHash!=previousHash", EA)
        self.assertIn("calculatedHash!=savedHash", EA)
        self.assertIn("candidate!=savedIntent", EA)
        self.assertIn("DEAL_CORRELATED_BY_POSITION", EA)
        self.assertIn("DEAL_POSITION_CORRELATION_AMBIGUOUS", EA)

    def test_deal_evidence_never_claims_close_or_releases_filled_lock(self):
        self.assertIn("This is an evidence ledger, not proof that a position is closed.", EA)
        self.assertIn('mgxOrderLifecycle.Transition(intentId,"CLOSED"', EA)
        self.assertIn("if(ProveIntentPositionsClosed(intentId))", EA)
        start = JOURNAL.index("bool IsTerminal(const string state)")
        end = JOURNAL.index("void RefreshLock(void)", start)
        self.assertNotIn('state=="FILLED"', JOURNAL[start:end])


if __name__ == "__main__":
    unittest.main()
