import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_order_lifecycle_ingest import (
    EXPECTED_FIELDS, GENESIS, audit_mt5_order_lifecycle_csv,
)


def make_row(sequence, event, *, previous_hash, intent_id="intent-001",
             filled="0", account="123456", server="Broker-Demo",
             symbol="EURUSD", timeframe="PERIOD_M15", magic="63012026",
             correlation="corr-001", order_ticket="", deal_ticket=""):
    values = {
        "sequence": str(sequence), "intent_id": intent_id, "event": event,
        "account_login": account, "server": server, "symbol": symbol,
        "timeframe": timeframe, "signal_bar_server_epoch": "1730000000",
        "magic_number": magic, "requested_volume": "0.10",
        "filled_volume": filled, "stop_loss": "1.08000",
        "take_profit": "1.12000", "order_ticket": order_ticket,
        "deal_ticket": deal_ticket, "retcode": "0",
        "correlation": correlation, "time_server_epoch": str(1730000100 + sequence),
        "previous_hash": previous_hash, "record_hash": "",
    }
    payload = "|".join(values[field] for field in EXPECTED_FIELDS[:-1])
    values["record_hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    return [values[field] for field in EXPECTED_FIELDS], values["record_hash"]


def write_journal(rows):
    handle = tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", delete=False)
    path = Path(handle.name)
    writer = csv.writer(handle)
    writer.writerows(rows)
    handle.close()
    return path


class Mt5OrderLifecycleIngestTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        first, head = make_row(1, "INTENT_RECORDED", previous_hash=GENESIS)
        second, head = make_row(2, "PARTIALLY_FILLED", previous_hash=head,
                                filled="0.04", order_ticket="77", deal_ticket="88")
        third, head = make_row(3, "PARTIALLY_FILLED", previous_hash=head,
                               filled="0.07", order_ticket="77", deal_ticket="89")
        fourth, head = make_row(4, "RECONCILIATION_NO_MATCH", previous_hash=head,
                                filled="0.07")
        self.rows = [first, second, third, fourth]
        self.path = write_journal(self.rows)
        self.addCleanup(lambda: self.path.unlink(missing_ok=True))

    def test_valid_hash_chain_and_incremental_partial_fills(self):
        result = audit_mt5_order_lifecycle_csv(
            self.path, expected_account_login="123456",
            expected_server="Broker-Demo", expected_symbol="EURUSD",
            expected_timeframe="PERIOD_M15", expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "VALID_READ_ONLY_AUDIT")
        self.assertEqual(result.rows_seen, 4)
        self.assertEqual(result.intents_seen, 1)
        self.assertEqual(result.final_states["intent-001"], "PARTIALLY_FILLED")
        self.assertEqual(result.unresolved_intents, ("intent-001",))
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_zero_order_and_deal_tickets_are_valid_empty_ticket_values(self):
        rows = [self.rows[0]]
        terminal, _ = make_row(2, "REJECTED_FINAL", previous_hash=self.rows[0][-1])
        path = write_journal(rows + [terminal])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_order_lifecycle_csv(path)
        self.assertEqual(result.final_states["intent-001"], "REJECTED_FINAL")

    def test_hash_tampering_is_rejected(self):
        rows = [list(row) for row in self.rows]
        rows[1][10] = "0.05"
        path = write_journal(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "record_hash_mismatch"):
            audit_mt5_order_lifecycle_csv(path)

    def test_sequence_gap_is_rejected(self):
        rows = [list(row) for row in self.rows]
        rows[1][0] = "3"
        path = write_journal(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "sequence_gap"):
            audit_mt5_order_lifecycle_csv(path)

    def test_identity_change_is_rejected(self):
        changed, _ = make_row(5, "RECONCILIATION_NO_MATCH",
                              previous_hash=self.rows[-1][-1], server="Other")
        path = write_journal(self.rows + [changed])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            audit_mt5_order_lifecycle_csv(path)

    def test_illegal_transition_is_rejected(self):
        rows = [self.rows[0]]
        illegal, _ = make_row(2, "CLOSED", previous_hash=self.rows[0][-1])
        path = write_journal(rows + [illegal])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "illegal_transition"):
            audit_mt5_order_lifecycle_csv(path)

    def test_expected_account_identity_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "account_login_does_not_match"):
            audit_mt5_order_lifecycle_csv(self.path, expected_account_login="999")

    def test_truncated_row_is_rejected(self):
        path = write_journal([self.rows[0], self.rows[1][:-1]])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "row_width_invalid"):
            audit_mt5_order_lifecycle_csv(path)

    def test_no_header_or_empty_file_is_not_accepted(self):
        path = write_journal([list(EXPECTED_FIELDS)])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "sequence_format_invalid"):
            audit_mt5_order_lifecycle_csv(path)


if __name__ == "__main__":
    unittest.main()
