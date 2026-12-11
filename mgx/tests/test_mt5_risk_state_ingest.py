import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_risk_state_ingest import (
    audit_mt5_risk_state_csv,
    audit_mt5_risk_state_backup,
    record_mt5_risk_state_backup,
    record_mt5_risk_state_csv,
)
from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal


def legacy_checksum(payload):
    value = 2166136261
    for ch in payload:
        value = (value * 16777619 + ord(ch)) % 4294967291
    return str(value)


def make_record(version="MGX_RISK_STATE_V3", *, login="123456", magic="63012026",
                scope="123_456", day="20261211", day_eq="10000.00000000",
                peak="12000.00000000", daily="0", drawdown="1"):
    fields = [version, login, magic, scope, day, day_eq, peak, daily]
    if version != "MGX_RISK_STATE_V1":
        fields.append(drawdown)
    payload = "|".join(fields)
    if version == "MGX_RISK_STATE_V3":
        checksum = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    else:
        checksum = legacy_checksum(payload)
    return "|".join(fields + [checksum]) + "\n"


class Mt5RiskStateIngestTests(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", encoding="ascii", newline="", delete=False)
        handle.write(text)
        handle.close()
        path = Path(handle.name)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        return path

    def test_v3_sha256_record_and_expected_identity(self):
        path = self.write(make_record())
        result = audit_mt5_risk_state_csv(
            path, expected_account_login="123456",
            expected_magic_number=63012026, expected_scope_hash="123_456",
        )
        self.assertEqual(result.status, "VALID_CHECKSUM_UNVERIFIED_SOURCE")
        self.assertTrue(result.checksum_valid)
        self.assertTrue(result.drawdown_lock)
        self.assertFalse(result.daily_lock)
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_valid_pre_reset_backup_is_audited_without_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / (
                "MGX_RiskState_123456_63012026_123_456.csv.bak.1797000000"
            )
            path.write_text(make_record(drawdown="1"), encoding="ascii")
            result = audit_mt5_risk_state_backup(
                path,
                expected_account_login="123456",
                expected_magic_number=63012026,
                expected_scope_hash="123_456",
            )
            self.assertEqual(result.status, "VALID_PRE_RESET_BACKUP_TIMESTAMP_UNVERIFIED")
            self.assertEqual(result.backup_timestamp_local_epoch, 1797000000)
            self.assertTrue(result.snapshot.drawdown_lock)
            self.assertFalse(result.execution_allowed)

    def test_backup_filename_must_match_expected_scope_and_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            wrong_scope = Path(directory) / (
                "MGX_RiskState_999999_63012026_123_456.csv.bak.1797000000"
            )
            wrong_scope.write_text(make_record(), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "filename_scope_mismatch"):
                audit_mt5_risk_state_backup(
                    wrong_scope, expected_account_login="123456",
                    expected_magic_number=63012026, expected_scope_hash="123_456",
                )
            malformed_time = Path(directory) / (
                "MGX_RiskState_123456_63012026_123_456.csv.bak.not-a-time"
            )
            malformed_time.write_text(make_record(), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "local_timestamp_invalid"):
                audit_mt5_risk_state_backup(
                    malformed_time, expected_account_login="123456",
                    expected_magic_number=63012026, expected_scope_hash="123_456",
                )

    def test_backup_must_be_valid_v2_or_v3_with_drawdown_lock_set(self):
        with tempfile.TemporaryDirectory() as directory:
            base = "MGX_RiskState_123456_63012026_123_456.csv.bak."
            unlocked = Path(directory) / (base + "1797000000")
            unlocked.write_text(make_record(drawdown="0"), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "missing_pre_reset_drawdown_lock"):
                audit_mt5_risk_state_backup(
                    unlocked, expected_account_login="123456",
                    expected_magic_number=63012026, expected_scope_hash="123_456",
                )
            legacy = Path(directory) / (base + "1797000001")
            legacy.write_text(make_record("MGX_RISK_STATE_V1", daily="1"), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "version_not_supported_for_reset"):
                audit_mt5_risk_state_backup(
                    legacy, expected_account_login="123456",
                    expected_magic_number=63012026, expected_scope_hash="123_456",
                )

    def test_backup_is_journaled_as_separate_audit_only_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            path = Path(directory) / (
                "MGX_RiskState_123456_63012026_123_456.csv.bak.1797000000"
            )
            path.write_text(make_record(drawdown="1"), encoding="ascii")
            kwargs = dict(
                actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:00:00Z",
                expected_account_login="123456",
                expected_magic_number=63012026,
                expected_scope_hash="123_456",
            )
            first = record_mt5_risk_state_backup(journal, path, **kwargs)
            retry = record_mt5_risk_state_backup(
                journal, path, **{**kwargs, "imported_at_utc": "2026-12-11T12:05:00Z"}
            )
            self.assertEqual(first.event_id, retry.event_id)
            self.assertEqual(journal.count, 1)
            self.assertEqual(first.payload["artifact_type"], "mt5_risk_state_pre_reset_backup")
            self.assertEqual(first.payload["backup"]["filename_time_local_epoch_unverified"], 1797000000)
            self.assertFalse(first.payload["execution_allowed"])
            self.assertFalse(first.payload["gfimac_ingestion"])
            self.assertFalse(first.payload["mieds_eligible"])
            self.assertEqual(first.payload["trade_signal"], "NO_TRADE")
            self.assertTrue(journal.verify())

    def test_backup_journal_rejects_changed_content_at_same_filename_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            path = Path(directory) / (
                "MGX_RiskState_123456_63012026_123_456.csv.bak.1797000000"
            )
            path.write_text(make_record(drawdown="1"), encoding="ascii")
            kwargs = dict(
                actor_ref="operator:test", source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:00:00Z",
                expected_account_login="123456", expected_magic_number=63012026,
                expected_scope_hash="123_456",
            )
            record_mt5_risk_state_backup(journal, path, **kwargs)
            path.write_text(make_record(peak="13000.00000000", drawdown="1"), encoding="ascii")
            with self.assertRaises(IdempotencyConflict):
                record_mt5_risk_state_backup(
                    journal, path, **{**kwargs, "imported_at_utc": "2026-12-11T12:01:00Z"}
                )
            self.assertEqual(journal.count, 1)

    def test_v1_legacy_lock_migrates_conservatively(self):
        path = self.write(make_record("MGX_RISK_STATE_V1", daily="1"))
        result = audit_mt5_risk_state_csv(path)
        self.assertTrue(result.daily_lock)
        self.assertTrue(result.drawdown_lock)

    def test_v2_legacy_checksum_and_drawdown_field(self):
        path = self.write(make_record("MGX_RISK_STATE_V2", daily="0", drawdown="1"))
        result = audit_mt5_risk_state_csv(path)
        self.assertTrue(result.drawdown_lock)

    def test_checksum_tampering_is_rejected(self):
        record = make_record()
        path = self.write(record.replace("12000.00000000", "13000.00000000"))
        with self.assertRaisesRegex(ValueError, "checksum_mismatch"):
            audit_mt5_risk_state_csv(path)

    def test_expected_identity_mismatch_is_rejected(self):
        path = self.write(make_record())
        with self.assertRaisesRegex(ValueError, "account_login_mismatch"):
            audit_mt5_risk_state_csv(path, expected_account_login="999999")

    def test_invalid_calendar_day_is_rejected_even_with_valid_checksum(self):
        path = self.write(make_record(day="20260230"))
        with self.assertRaisesRegex(ValueError, "day_key_invalid"):
            audit_mt5_risk_state_csv(path)

    def test_invalid_equity_and_lock_values_are_rejected(self):
        path = self.write(make_record(day_eq="0.00000000"))
        with self.assertRaisesRegex(ValueError, "day_start_equity_must_be_positive"):
            audit_mt5_risk_state_csv(path)
        path2 = self.write(make_record(daily="2"))
        with self.assertRaisesRegex(ValueError, "daily_lock_invalid"):
            audit_mt5_risk_state_csv(path2)

    def test_extra_record_or_wrong_field_count_is_rejected(self):
        path = self.write(make_record() + make_record())
        with self.assertRaisesRegex(ValueError, "exactly_one_record"):
            audit_mt5_risk_state_csv(path)

    def test_phase3_snapshot_retry_deduplicates_and_new_snapshot_appends(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            first_path = self.write(make_record())
            first = record_mt5_risk_state_csv(
                journal, first_path, actor_ref="operator:test", source_instance_ref="terminal-a",
                expected_account_login="123456", expected_magic_number=63012026,
                expected_scope_hash="123_456",
                imported_at_utc="2026-12-11T12:00:00Z",
            )
            retry = record_mt5_risk_state_csv(
                journal, first_path, actor_ref="operator:test", source_instance_ref="terminal-a",
                expected_account_login="123456", expected_magic_number=63012026,
                expected_scope_hash="123_456",
                imported_at_utc="2026-12-11T12:05:00Z",
            )
            self.assertEqual(first.event_hash, retry.event_hash)
            self.assertEqual(journal.count, 1)
            second_path = self.write(make_record(peak="12500.00000000"))
            second = record_mt5_risk_state_csv(
                journal, second_path, actor_ref="operator:test", source_instance_ref="terminal-a",
                expected_account_login="123456", expected_magic_number=63012026,
                expected_scope_hash="123_456",
                imported_at_utc="2026-12-11T12:06:00Z",
            )
            self.assertNotEqual(first.event_id, second.event_id)
            self.assertEqual(journal.count, 2)
            self.assertTrue(all(event.event_type == "research_artifact" for event in journal.list_events()))
            self.assertFalse(second.payload["execution_allowed"])
            self.assertFalse(second.payload["gfimac_ingestion"])
            self.assertTrue(journal.verify())

    def test_corrupt_file_never_appends_to_phase3(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            path = self.write(make_record().replace("10000.00000000", "9000.00000000"))
            with self.assertRaisesRegex(ValueError, "checksum_mismatch"):
                record_mt5_risk_state_csv(
                    journal, path, actor_ref="operator:test", source_instance_ref="terminal-a",
                    expected_account_login="123456", expected_magic_number=63012026,
                    expected_scope_hash="123_456",
                    imported_at_utc="2026-12-11T12:00:00Z",
                )
            self.assertEqual(journal.count, 0)


if __name__ == "__main__":
    unittest.main()
