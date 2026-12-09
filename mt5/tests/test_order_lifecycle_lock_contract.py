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

    def test_deal_evidence_never_claims_close_or_releases_filled_lock(self):
        self.assertIn("This is an evidence ledger, not proof that a position is closed.", EA)
        self.assertNotIn('mgxOrderLifecycle.Transition(lifecycleIntentId,"CLOSED"', EA)
        start = JOURNAL.index("bool IsTerminal(const string state)")
        end = JOURNAL.index("void RefreshLock(void)", start)
        self.assertNotIn('state=="FILLED"', JOURNAL[start:end])


if __name__ == "__main__":
    unittest.main()
