"""Behavioral tests for the offline MGX order-journal reference model.

These tests exercise persisted bytes and recovery, not MQL5 runtime behavior.
The expectedFailure documents the known no-anchor tail-truncation limitation.
"""
import json
import tempfile
import unittest
from pathlib import Path

from mgx.order_lifecycle import (
    Intent, LifecycleError, OrderJournal, State,
    PositionDealEvidence, prove_hedging_intent_closed,
)


class OrderJournalBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "orders.jsonl"
        self.intent = Intent.create(
            account="demo-123", server="Broker-Demo", symbol="EURUSD",
            timeframe="M15", signal_bar=1796800000, direction="BUY",
            magic=63012026, requested_volume=0.10,
            stop_loss=1.0800, take_profit=1.1000,
        )

    def tearDown(self):
        self.temp.cleanup()

    def create_intent(self):
        journal = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        journal.record_intent(self.intent)
        return journal

    def test_incomplete_final_record_fails_closed(self):
        self.create_intent()
        with self.path.open("ab") as stream:
            stream.write(b'{"schema":1,"seq":2')
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_changed_field_fails_hash_validation(self):
        self.create_intent()
        row = json.loads(self.path.read_text().splitlines()[0])
        row["details"] = {"order": 987654}
        self.path.write_text(json.dumps(row, separators=(",", ":")) + "\n")
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_reordered_records_fail_sequence_or_chain_validation(self):
        journal = self.create_intent()
        journal.transition(self.intent.intent_id, State.ACCEPTED_WORKING)
        rows = self.path.read_text().splitlines()
        self.path.write_text("\n".join(reversed(rows)) + "\n")
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_duplicate_record_fails_sequence_validation(self):
        journal = self.create_intent()
        journal.transition(self.intent.intent_id, State.ACCEPTED_WORKING)
        rows = self.path.read_text().splitlines()
        self.path.write_text("\n".join(rows + [rows[-1]]) + "\n")
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    @unittest.expectedFailure
    def test_removed_valid_tail_record_is_detected(self):
        journal = self.create_intent()
        journal.transition(self.intent.intent_id, State.ACCEPTED_WORKING)
        rows = self.path.read_text().splitlines()
        self.path.write_text(rows[0] + "\n")
        # A local chain without a separately trusted head cannot detect this.
        with self.assertRaises(LifecycleError):
            OrderJournal(self.path, account="demo-123", server="Broker-Demo")

    def test_partial_fill_then_cancelled_partial_stays_unresolved_until_close(self):
        journal = self.create_intent()
        key = self.intent.intent_id
        journal.transition(key, State.PARTIALLY_FILLED, details={"filled": 0.04})
        journal.transition(key, State.CANCEL_PENDING)
        journal.transition(key, State.CANCELLED_PARTIAL)
        self.assertFalse(journal.may_submit_new_intent())
        # No position-close proof is represented by this reference-model event.
        # Keep the intent unresolved rather than synthesizing a CLOSED event.
        self.assertEqual(journal.state(key), State.CANCELLED_PARTIAL)

    def test_late_fill_after_cancel_confirmation_keeps_intent_locked(self):
        journal = self.create_intent()
        key = self.intent.intent_id
        journal.transition(key, State.PARTIALLY_FILLED, details={"filled": 0.04})
        journal.transition(key, State.CANCEL_PENDING)
        journal.transition(key, State.CANCELLED_PARTIAL)
        # Broker may deliver a final partial Deal after the order-delete event.
        journal.transition(key, State.CANCELLED_PARTIAL, details={"filled": 0.06})
        self.assertEqual(journal.state(key), State.CANCELLED_PARTIAL)
        self.assertFalse(journal.may_submit_new_intent())
        # If the late Deal completes the requested volume, retain the lock as FILLED.
        journal.transition(key, State.FILLED, details={"filled": 0.10})
        self.assertEqual(journal.state(key), State.FILLED)
        self.assertFalse(journal.may_submit_new_intent())

    def test_history_unavailable_is_evidence_not_unlock(self):
        journal = self.create_intent()
        key = self.intent.intent_id
        journal.record_evidence(key, "RECONCILIATION_HISTORY_UNAVAILABLE")
        self.assertEqual(journal.state(key), State.INTENT_RECORDED)
        self.assertFalse(journal.may_submit_new_intent())


    def test_close_by_out_by_reconciles_as_closed_volume(self):
        ledger = [PositionDealEvidence(77, "EURUSD", 63012026, "IN", 0.10,
                                       self.intent.intent_id)]
        history = ledger + [PositionDealEvidence(77, "EURUSD", 0, "OUT_BY", 0.10)]
        self.assertTrue(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, history, live_position_ids=set(),
            active_orders=[], history_available=True, ledger_valid=True))

    def test_partial_position_close_does_not_close_until_all_volume_is_reconciled(self):
        ledger = [PositionDealEvidence(77, "EURUSD", 63012026, "IN", 0.10,
                                       self.intent.intent_id)]
        partial_history = ledger + [PositionDealEvidence(77, "EURUSD", 0, "OUT", 0.04)]
        self.assertFalse(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, partial_history, live_position_ids={77},
            active_orders=[], history_available=True, ledger_valid=True))
        complete_history = partial_history + [
            PositionDealEvidence(77, "EURUSD", 0, "OUT", 0.06)]
        self.assertTrue(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, complete_history, live_position_ids=set(),
            active_orders=[], history_available=True, ledger_valid=True))

    def test_unavailable_history_or_same_scope_pending_order_blocks_close(self):
        ledger = [PositionDealEvidence(77, "EURUSD", 63012026, "IN", 0.10,
                                       self.intent.intent_id)]
        history = ledger + [PositionDealEvidence(77, "EURUSD", 0, "OUT", 0.10)]
        self.assertFalse(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, history, live_position_ids=set(),
            active_orders=[], history_available=False, ledger_valid=True))
        self.assertFalse(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, history, live_position_ids=set(),
            active_orders=[("EURUSD", 63012026)], history_available=True,
            ledger_valid=True))

    def test_netting_inout_is_rejected_by_hedging_close_proof(self):
        ledger = [PositionDealEvidence(77, "EURUSD", 63012026, "IN", 0.10,
                                       self.intent.intent_id)]
        history = ledger + [PositionDealEvidence(77, "EURUSD", 63012026, "INOUT", 0.10)]
        self.assertFalse(prove_hedging_intent_closed(
            self.intent.intent_id, ledger, history, live_position_ids=set(),
            active_orders=[], history_available=True, ledger_valid=True))

    def test_restart_recovers_partial_state_and_hash_head(self):
        journal = self.create_intent()
        key = self.intent.intent_id
        journal.transition(key, State.PARTIALLY_FILLED, details={"filled": 0.04})
        expected_head = journal.head_hash
        restored = OrderJournal(self.path, account="demo-123", server="Broker-Demo")
        self.assertEqual(restored.state(key), State.PARTIALLY_FILLED)
        self.assertEqual(restored.head_hash, expected_head)
        self.assertFalse(restored.may_submit_new_intent())


if __name__ == "__main__":
    unittest.main()
