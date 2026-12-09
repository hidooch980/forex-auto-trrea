from pathlib import Path
import unittest

JOURNAL = Path("mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")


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
        ea = Path("mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", ea)
        self.assertIn("InpStartEnabled=false", ea)
        self.assertIn("InpAllowNewEntries=false", ea)


if __name__ == "__main__":
    unittest.main()
