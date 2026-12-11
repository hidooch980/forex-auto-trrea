import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_deal_lifecycle_reconcile import (
    audit_mt5_deal_lifecycle_pair,
    record_mt5_deal_lifecycle_reconciliation,
)
from mgx.phase3_runtime import Phase3Journal


def make_lifecycle_row(sequence, *, intent="123456-63012026-EURUSD-5-1797000000-1",
                       event="INTENT_RECORDED", deal="0", order="0", filled="0.00000000",
                       previous_hash="GENESIS"):
    values = [
        str(sequence), intent, event, "123456", "Broker-Demo", "EURUSD",
        "PERIOD_M5", "1797000000", "63012026", "0.10000000",
        "0.10000000", "1.05000", "1.15000", order, deal, "0",
        "corr-001", "1797000001", previous_hash,
    ]
    digest = hashlib.sha256("|".join(values).encode("utf-8")).hexdigest().upper()
    return values + [digest], digest


def make_lifecycle_fill_row(sequence, previous_hash, *, deal="9001", order="8001",
                            intent="123456-63012026-EURUSD-5-1797000000-1"):
    values = [
        str(sequence), intent, "PARTIALLY_FILLED", "123456", "Broker-Demo",
        "EURUSD", "PERIOD_M5", "1797000000", "63012026", "0.10000000",
        "0.10000000", "1.05000", "1.15000", order, deal, "0",
        "corr-001", "1797000002", previous_hash,
    ]
    digest = hashlib.sha256("|".join(values).encode("utf-8")).hexdigest().upper()
    return values + [digest], digest


def make_deal_row(sequence, *, intent="123456-63012026-EURUSD-5-1797000000-1",
                  deal="9001", order="8001", entry="0", previous_hash="GENESIS"):
    values = [
        str(sequence), deal, order, "7001", entry, "0.10000000",
        "EURUSD", "63012026", "entry comment", intent, "1797000001",
        previous_hash,
    ]
    digest = hashlib.sha256("|".join(values).encode("utf-8")).hexdigest().upper()
    return values + [digest], digest


def write_rows(rows):
    handle = tempfile.NamedTemporaryFile("w", newline="", encoding="cp1252", delete=False)
    path = Path(handle.name)
    csv.writer(handle).writerows(rows)
    handle.close()
    return path


class Mt5DealLifecycleReconcileTests(unittest.TestCase):
    def setUp(self):
        intent, intent_hash = make_lifecycle_row(1)
        fill, _ = make_lifecycle_fill_row(2, intent_hash)
        life = [intent, fill]
        deal, _ = make_deal_row(1)
        self.life = write_rows(life)
        self.deal = write_rows([deal])
        self.addCleanup(lambda: self.life.unlink(missing_ok=True))
        self.addCleanup(lambda: self.deal.unlink(missing_ok=True))

    def test_matching_local_ledgers_are_consistent_but_non_authoritative(self):
        result = audit_mt5_deal_lifecycle_pair(
            self.life, self.deal,
            expected_account_login="123456", expected_server="Broker-Demo",
            expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
            expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "CONSISTENT_LOCAL_EVIDENCE")
        self.assertEqual(result.matched_deals, ("9001",))
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_unmapped_deal_requires_review(self):
        row, _ = make_deal_row(1, intent="")
        path = write_rows([row])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_deal_lifecycle_pair(
            self.life, path,
            expected_account_login="123456", expected_server="Broker-Demo",
            expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
            expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "REVIEW_REQUIRED")
        self.assertEqual(result.unmapped_deals, ("9001",))

    def test_missing_lifecycle_pair_requires_review(self):
        intent, intent_hash = make_lifecycle_row(1)
        fill, _ = make_lifecycle_fill_row(2, intent_hash, deal="9002")
        path = write_rows([intent, fill])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_deal_lifecycle_pair(
            path, self.deal,
            expected_account_login="123456", expected_server="Broker-Demo",
            expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
            expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "REVIEW_REQUIRED")
        self.assertEqual(result.missing_lifecycle_deal_pairs, ("9001",))
        self.assertEqual(result.missing_deal_evidence_pairs, ("9002",))

    def test_inout_reversal_always_requires_review(self):
        row, _ = make_deal_row(1, entry="2")
        path = write_rows([row])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_deal_lifecycle_pair(
            self.life, path,
            expected_account_login="123456", expected_server="Broker-Demo",
            expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
            expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "REVIEW_REQUIRED")
        self.assertEqual(result.ambiguous_inout_deals, ("9001",))

    def test_mismatched_account_or_server_fails_validation(self):
        with self.assertRaisesRegex(ValueError, "account_login_does_not_match"):
            audit_mt5_deal_lifecycle_pair(
                self.life, self.deal,
                expected_account_login="999999", expected_server="Broker-Demo",
                expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
                expected_magic_number=63012026,
            )
        with self.assertRaisesRegex(ValueError, "server_does_not_match"):
            audit_mt5_deal_lifecycle_pair(
                self.life, self.deal,
                expected_account_login="123456", expected_server="Other-Server",
                expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
                expected_magic_number=63012026,
            )

    def test_phase3_persists_audit_report_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            kwargs = dict(
                actor_ref="operator:test", source_instance_ref="terminal-a",
                expected_account_login="123456", expected_server="Broker-Demo",
                expected_symbol="EURUSD", expected_timeframe="PERIOD_M5",
                expected_magic_number=63012026,
            )
            first = record_mt5_deal_lifecycle_reconciliation(
                journal, self.life, self.deal, imported_at_utc="2026-12-11T12:00:00Z",
                **kwargs,
            )
            second = record_mt5_deal_lifecycle_reconciliation(
                journal, self.life, self.deal, imported_at_utc="2026-12-11T12:05:00Z",
                **kwargs,
            )
            self.assertEqual(first.event_hash, second.event_hash)
            self.assertEqual(journal.count, 1)
            self.assertFalse(first.payload["execution_allowed"])
            self.assertFalse(first.payload["gfimac_ingestion"])
            self.assertTrue(journal.verify())


if __name__ == "__main__":
    unittest.main()
