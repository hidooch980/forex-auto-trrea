import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_financial_reconcile import (
    BROKER_FIELDS, LEDGER_FIELDS, PAYLOAD_FIELDS, reconcile_financial_deals,
)
from mgx.mt5_export_evidence import archive_raw_mt5_export
from mgx.mt5_normalization_evidence import archive_normalized_mt5_export


SCOPE = {"account": "123456", "server": "Broker-Demo", "currency": "USD"}


def deal(**overrides):
    row = {
        "deal": "70001", "order": "80001", "position": "90001",
        "symbol": "EURUSD", "magic": "42", "deal_type": "0", "entry": "0",
        "reason": "0", "volume": "0.10", "price": "1.1000000000000000",
        "profit": "0.00", "commission": "-0.35", "swap": "0.00",
        "fee": "0.00", "time_msc": "1796803200123", "deal_time": "1796803200",
        "comment": "test-deal",
    }
    row.update(overrides)
    return row


def ledger_row(data, sequence=1, previous_hash="GENESIS"):
    row = {
        "sequence": str(sequence), **SCOPE, **data,
        "previous_hash": previous_hash, "record_hash": "",
    }
    payload = "|".join(row[field] for field in PAYLOAD_FIELDS)
    row["record_hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    return row


class FinancialReconciliationTests(unittest.TestCase):
    def write_sources(self, ledger_rows, broker_rows):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        ledger_path = root / "ledger.csv"
        broker_path = root / "broker.csv"
        with ledger_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            for row in ledger_rows:
                writer.writerow([row[field] for field in LEDGER_FIELDS])
        with broker_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=BROKER_FIELDS)
            writer.writeheader()
            writer.writerows([{**SCOPE, **row} for row in broker_rows])
        return ledger_path, broker_path

    def reconcile(self, ledger_rows, broker_rows, **kwargs):
        ledger, broker = self.write_sources(ledger_rows, broker_rows)
        return reconcile_financial_deals(
            ledger, broker, **SCOPE, **kwargs
        )

    def test_exact_match_is_not_claimed_complete_without_operator_attestation(self):
        row = deal()
        report = self.reconcile([ledger_row(row)], [row])
        self.assertEqual(report["status"], "MATCHED_EXPORT_COMPLETENESS_UNVERIFIED")
        self.assertEqual(report["counts"]["matched_deals"], 1)
        self.assertEqual(report["broker_export_completeness"], "NOT_VERIFIED")
        self.assertFalse(report["execution_allowed"])

    def test_operator_attested_complete_export_can_be_labelled_attested_match(self):
        row = deal()
        report = self.reconcile([ledger_row(row)], [row], broker_export_complete=True)
        self.assertEqual(report["status"], "MATCHED_OPERATOR_ATTESTED_EXPORT")
        self.assertEqual(report["broker_export_completeness"], "OPERATOR_ASSERTED")

    def test_deal_in_broker_export_but_not_ledger_is_reported(self):
        row = deal()
        report = self.reconcile([], [row])
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["missing_from_ledger"], ["70001"])

    def test_ledger_deal_absent_from_export_is_not_claimed_invalid(self):
        row = deal()
        report = self.reconcile([ledger_row(row)], [])
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["absent_from_broker_export"], ["70001"])
        self.assertIn("may mean the export is incomplete", report["limitations"][1])

    def test_financial_field_conflict_is_reported(self):
        original = deal()
        broker = deal(commission="-0.40")
        report = self.reconcile([ledger_row(original)], [broker])
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["conflicts"], [{"deal": "70001", "fields": ["commission"]}])

    def test_decimal_formatting_differences_do_not_create_false_conflict(self):
        original = deal(volume="0.10000000", price="1.1000000000000000")
        broker = deal(volume="0.1", price="1.1")
        report = self.reconcile([ledger_row(original)], [broker])
        self.assertEqual(report["counts"]["matched_deals"], 1)

    def test_hash_chain_tampering_is_rejected(self):
        row = ledger_row(deal())
        row["profit"] = "9.99"
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.reconcile([row], [deal()])

    def test_duplicate_ledger_ticket_is_rejected(self):
        row = ledger_row(deal())
        duplicate = ledger_row(deal(), sequence=2, previous_hash=row["record_hash"])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.reconcile([row, duplicate], [deal()])

    def test_duplicate_broker_ticket_is_rejected(self):
        row = deal()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.reconcile([ledger_row(row)], [row, row])

    def test_account_scope_mismatch_is_rejected(self):
        row = ledger_row(deal())
        row["server"] = "Other-Server"
        payload = "|".join(row[field] for field in PAYLOAD_FIELDS)
        row["record_hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
        with self.assertRaisesRegex(ValueError, "account_scope_mismatch"):
            self.reconcile([row], [deal()])

    def test_broker_schema_must_be_explicit_and_complete(self):
        row = deal()
        ledger, broker = self.write_sources([ledger_row(row)], [row])
        with broker.open("w", encoding="utf-8") as stream:
            stream.write("deal,profit\n70001,0\n")
        with self.assertRaisesRegex(ValueError, "schema_mismatch"):
            reconcile_financial_deals(ledger, broker, **SCOPE)


if __name__ == "__main__":
    unittest.main()
