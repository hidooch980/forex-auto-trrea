import json
import tempfile
import unittest
from pathlib import Path

from mgx.order_lifecycle import (
    Intent, LifecycleError, OrderJournal, State,
)


class OrderJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "orders.jsonl"
        self.intent = Intent.create(
            account="demo-123", server="Broker-Demo", symbol="EURUSD",
            timeframe="M15", signal_bar=1730000000, direction="BUY",
            magic=63012026, requested_volume=0.1, stop_loss=1.08,
            take_profit=1.12,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_intent_is_fsynced_and_blocks_another_submission_while_open(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        self.assertEqual(key, self.intent.intent_id)
        self.assertFalse(journal.may_submit_new_intent())
        self.assertEqual(journal.state(key), State.INTENT_RECORDED)

    def test_partial_fill_cancel_and_close_lifecycle(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.ACCEPTED_WORKING, details={"order": 77})
        journal.transition(key, State.PARTIALLY_FILLED, details={"deal": 88, "volume": 0.04})
        journal.transition(key, State.CANCEL_PENDING)
        journal.transition(key, State.CANCELLED_PARTIAL, details={"filled": 0.04, "cancelled": 0.06})
        self.assertFalse(journal.may_submit_new_intent())
        journal.transition(key, State.CLOSED, details={"position_closed": True})
        self.assertTrue(journal.may_submit_new_intent())

    def test_ambiguous_submission_survives_restart_and_never_allows_retry(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.SUBMISSION_UNKNOWN, details={"retcode": 0})
        restored = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        self.assertEqual(restored.state(key), State.SUBMISSION_UNKNOWN)
        self.assertFalse(restored.may_submit_new_intent())
        with self.assertRaises(LifecycleError):
            restored.transition(key, State.ACCEPTED_WORKING)

    def test_unknown_requires_reconciliation_before_terminal_resolution(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.SUBMISSION_UNKNOWN)
        journal.transition(key, State.RECONCILIATION_MATCHED, details={"order": 77, "review_required": True})
        self.assertFalse(journal.may_submit_new_intent())
        journal.transition(key, State.CLOSED, details={"operator_review": "approved"})
        self.assertTrue(journal.may_submit_new_intent())

    def test_interrupted_intent_can_be_matched_without_automatic_unlock(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.RECONCILIATION_MATCHED,
                           details={"order": 99, "operator_review": "required"})
        restored = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        self.assertEqual(restored.state(key), State.RECONCILIATION_MATCHED)
        self.assertFalse(restored.may_submit_new_intent())

    def test_incremental_partial_fill_transition_matches_mql5_contract(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.PARTIALLY_FILLED, details={"filled": 0.04})
        journal.transition(key, State.PARTIALLY_FILLED, details={"filled": 0.07})
        restored = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        self.assertEqual(restored.state(key), State.PARTIALLY_FILLED)
        self.assertFalse(restored.may_submit_new_intent())

    def test_illegal_transition_is_rejected(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        with self.assertRaises(LifecycleError):
            journal.transition(key, State.CLOSED)

    def test_duplicate_intent_is_rejected(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        journal.record_intent(self.intent)
        with self.assertRaises(LifecycleError):
            journal.record_intent(self.intent)

    def test_account_or_server_mismatch_fails_closed(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        journal.record_intent(self.intent)
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="other", server="Broker-Demo")
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Other")

    def test_tampering_is_detected(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        journal.record_intent(self.intent)
        lines = self.path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        record["details"]["changed"] = True
        lines[0] = json.dumps(record)
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_history_unavailable_evidence_keeps_intent_locked(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.SUBMISSION_UNKNOWN)
        journal.record_evidence(key, "RECONCILIATION_HISTORY_UNAVAILABLE")
        restored = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        self.assertEqual(restored.state(key), State.SUBMISSION_UNKNOWN)
        self.assertFalse(restored.may_submit_new_intent())

    def test_truncated_tail_fails_closed(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        journal.record_intent(self.intent)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write('{"schema":1,"seq":2')
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_no_match_does_not_clear_unknown_state(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        key = journal.record_intent(self.intent)
        journal.transition(key, State.SUBMISSION_UNKNOWN)
        # Negative read-only evidence is not a broker rejection and cannot unlock.
        journal.record_evidence(key, "RECONCILIATION_NO_MATCH",
                                details={"history": "queried", "matches": 0})
        self.assertEqual(journal.state(key), State.SUBMISSION_UNKNOWN)
        self.assertFalse(journal.may_submit_new_intent())


if __name__ == "__main__":
    unittest.main()
