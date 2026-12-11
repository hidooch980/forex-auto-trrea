"""Read-only validator and Phase 3 evidence importer for MGX RiskState snapshots.

The EA snapshot is a single pipe-delimited ANSI record in FILE_COMMON. This
module validates V1/V2 legacy checksums and V3 SHA-256 checksums. It does not
read terminal Global Variables or the sidecar lock file, and it cannot prove
that a copied file is the current broker state.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re


VERSION_FIELDS = {
    "MGX_RISK_STATE_V1": 9,
    "MGX_RISK_STATE_V2": 10,
    "MGX_RISK_STATE_V3": 10,
}
SCOPE_RE = re.compile(r"[0-9]+_[0-9]+")
UINT_RE = re.compile(r"(?:0|[1-9][0-9]*)")
DECIMAL_RE = re.compile(r"(?:0|[1-9][0-9]*)\.[0-9]{8}")
HEX_SHA256_RE = re.compile(r"[0-9A-F]{64}")


@dataclass(frozen=True)
class RiskStateImportResult:
    version: str
    account_login: str
    magic_number: int
    scope_hash: str
    day_key: int
    day_start_equity: str
    equity_peak: str
    daily_lock: bool
    drawdown_lock: bool
    checksum_valid: bool
    raw_sha256: str
    status: str
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _positive_decimal(value: str, field: str) -> Decimal:
    if not isinstance(value, str) or not DECIMAL_RE.fullmatch(value):
        raise ValueError(f"{field}_format_invalid")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field}_invalid") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError(f"{field}_must_be_positive_finite")
    return parsed


def _legacy_checksum(payload: str) -> int:
    hash_value = 2166136261
    for character in payload:
        codepoint = ord(character)
        if codepoint > 0xFFFF:
            raise ValueError("legacy_checksum_payload_must_be_ascii_bmp")
        hash_value = (hash_value * 16777619 + codepoint) % 4294967291
    return hash_value


def audit_mt5_risk_state_csv(
    path: str | Path,
    *,
    expected_account_login: str | None = None,
    expected_magic_number: int | None = None,
    expected_scope_hash: str | None = None,
    max_bytes: int = 1024,
) -> RiskStateImportResult:
    """Validate one exact RiskState record; never repairs or changes the file."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 1024:
        raise ValueError("max_bytes_must_be_between_1_and_1024")
    raw = Path(path).read_bytes()
    if not raw:
        raise ValueError("risk_state_file_is_empty")
    if len(raw) > max_bytes:
        raise ValueError("risk_state_file_exceeds_1024_bytes")
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError("risk_state_file_must_be_ascii_ansi_record") from exc

    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter="|", strict=True)
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError("risk_state_csv_malformed") from exc
    if len(rows) != 1:
        raise ValueError("risk_state_must_contain_exactly_one_record")
    fields = rows[0]
    if not fields or fields[0] not in VERSION_FIELDS:
        raise ValueError("risk_state_version_unsupported")
    version = fields[0]
    if len(fields) != VERSION_FIELDS[version]:
        raise ValueError("risk_state_field_count_mismatch")
    if any(field == "" for field in fields):
        raise ValueError("risk_state_empty_field")

    login, magic_text, scope_hash = fields[1:4]
    if not UINT_RE.fullmatch(login) or login == "0":
        raise ValueError("risk_state_account_login_invalid")
    if not UINT_RE.fullmatch(magic_text):
        raise ValueError("risk_state_magic_number_invalid")
    if not SCOPE_RE.fullmatch(scope_hash):
        raise ValueError("risk_state_scope_hash_invalid")
    scope_parts = [int(part) for part in scope_hash.split("_")]
    if not (0 <= scope_parts[0] < 4294967291 and 0 <= scope_parts[1] < 4294967279):
        raise ValueError("risk_state_scope_hash_out_of_range")

    if expected_account_login is not None and str(expected_account_login) != login:
        raise ValueError("risk_state_account_login_mismatch")
    magic_number = int(magic_text)
    if expected_magic_number is not None:
        if isinstance(expected_magic_number, bool) or not isinstance(expected_magic_number, int) or expected_magic_number < 0:
            raise ValueError("expected_magic_number_must_be_nonnegative_integer")
        if expected_magic_number != magic_number:
            raise ValueError("risk_state_magic_number_mismatch")
    if expected_scope_hash is not None and expected_scope_hash != scope_hash:
        raise ValueError("risk_state_scope_hash_mismatch")

    day_text = fields[4]
    if not re.fullmatch(r"[0-9]{8}", day_text):
        raise ValueError("risk_state_day_key_format_invalid")
    day_key = int(day_text)
    try:
        date(day_key // 10000, (day_key // 100) % 100, day_key % 100)
    except ValueError as exc:
        raise ValueError("risk_state_day_key_invalid") from exc

    day_equity = _positive_decimal(fields[5], "day_start_equity")
    peak_equity = _positive_decimal(fields[6], "equity_peak")
    if fields[7] not in {"0", "1"}:
        raise ValueError("risk_state_daily_lock_invalid")
    daily_lock = fields[7] == "1"

    if version == "MGX_RISK_STATE_V1":
        drawdown_lock = daily_lock
        payload = "|".join(fields[:8])
        checksum_text = fields[8]
        if not UINT_RE.fullmatch(checksum_text):
            raise ValueError("risk_state_legacy_checksum_format_invalid")
        checksum_valid = _legacy_checksum(payload) == int(checksum_text)
    else:
        if fields[8] not in {"0", "1"}:
            raise ValueError("risk_state_drawdown_lock_invalid")
        drawdown_lock = fields[8] == "1"
        payload = "|".join(fields[:9])
        checksum_text = fields[9]
        if version == "MGX_RISK_STATE_V3":
            if not HEX_SHA256_RE.fullmatch(checksum_text):
                raise ValueError("risk_state_sha256_format_invalid")
            expected_checksum = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
            checksum_valid = expected_checksum == checksum_text
        else:
            if not UINT_RE.fullmatch(checksum_text):
                raise ValueError("risk_state_legacy_checksum_format_invalid")
            checksum_valid = _legacy_checksum(payload) == int(checksum_text)

    if not checksum_valid:
        raise ValueError("risk_state_checksum_mismatch")
    return RiskStateImportResult(
        version=version,
        account_login=login,
        magic_number=magic_number,
        scope_hash=scope_hash,
        day_key=day_key,
        day_start_equity=format(day_equity, ".8f"),
        equity_peak=format(peak_equity, ".8f"),
        daily_lock=daily_lock,
        drawdown_lock=drawdown_lock,
        checksum_valid=True,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        status="VALID_CHECKSUM_UNVERIFIED_SOURCE",
    )



@dataclass(frozen=True)
class RiskStateBackupAuditResult:
    backup_filename: str
    backup_timestamp_local_epoch: int
    snapshot: RiskStateImportResult
    status: str = "VALID_PRE_RESET_BACKUP_TIMESTAMP_UNVERIFIED"
    execution_allowed: bool = False


def audit_mt5_risk_state_backup(
    path: str | Path,
    *,
    expected_account_login: str,
    expected_magic_number: int,
    expected_scope_hash: str,
) -> RiskStateBackupAuditResult:
    """Validate one reset-script backup; never restores, repairs, or changes it.

    The numeric suffix is the EA's TimeLocal() filename token. It is only a
    local-clock label: it is not UTC, not an authenticated timestamp, and
    cannot establish snapshot capture time or freshness.
    """
    backup_path = Path(path)
    base_name = (
        f"MGX_RiskState_{expected_account_login}_{expected_magic_number}_"
        f"{expected_scope_hash}.csv.bak."
    )
    if not backup_path.name.startswith(base_name):
        raise ValueError("risk_state_backup_filename_scope_mismatch")
    timestamp_text = backup_path.name[len(base_name):]
    if not re.fullmatch(r"[1-9][0-9]{0,11}", timestamp_text):
        raise ValueError("risk_state_backup_local_timestamp_invalid")
    snapshot = audit_mt5_risk_state_csv(
        backup_path,
        expected_account_login=expected_account_login,
        expected_magic_number=expected_magic_number,
        expected_scope_hash=expected_scope_hash,
    )
    if snapshot.version not in {"MGX_RISK_STATE_V2", "MGX_RISK_STATE_V3"}:
        raise ValueError("risk_state_backup_version_not_supported_for_reset")
    if not snapshot.drawdown_lock:
        raise ValueError("risk_state_backup_missing_pre_reset_drawdown_lock")
    return RiskStateBackupAuditResult(
        backup_filename=backup_path.name,
        backup_timestamp_local_epoch=int(timestamp_text),
        snapshot=snapshot,
    )



def record_mt5_risk_state_backup(
    journal: "Phase3Journal",
    path: str | Path,
    *,
    actor_ref: str,
    source_instance_ref: str,
    imported_at_utc: str,
    expected_account_login: str,
    expected_magic_number: int,
    expected_scope_hash: str,
) -> "StoredEvent":
    """Append one validated pre-reset backup as distinct, audit-only evidence.

    The TimeLocal filename suffix is preserved only as an untrusted local-clock
    label. This function never restores or changes RiskState and grants no
    trading authority.
    """
    from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal, StoredEvent

    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")
    if (
        not isinstance(source_instance_ref, str)
        or not source_instance_ref.strip()
        or len(source_instance_ref) > 200
        or not source_instance_ref.isascii()
        or "|" in source_instance_ref
    ):
        raise ValueError("source_instance_ref_must_be_nonempty_ascii_scope_label")
    if not journal.verify():
        raise ValueError("phase3_journal_chain_invalid")

    backup = audit_mt5_risk_state_backup(
        path,
        expected_account_login=expected_account_login,
        expected_magic_number=expected_magic_number,
        expected_scope_hash=expected_scope_hash,
    )
    snapshot = backup.snapshot
    scope_identity = [
        snapshot.account_login, str(snapshot.magic_number), snapshot.scope_hash,
        source_instance_ref.strip(),
    ]
    scope = hashlib.sha256(json.dumps(
        scope_identity, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    backup_identity = [
        scope, str(backup.backup_timestamp_local_epoch), snapshot.raw_sha256,
    ]
    backup_hash = hashlib.sha256(json.dumps(
        backup_identity, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    subject_id = "mt5-risk-state-backup-" + scope
    event_id = subject_id + "-" + backup_hash
    idempotency_key = "mt5-risk-state-backup:" + scope + ":" + backup_hash
    payload = {
        "schema_version": "1",
        "artifact_type": "mt5_risk_state_pre_reset_backup",
        "disposition": "AUDIT_EVIDENCE_ONLY",
        "evidence_status": "CHECKSUM_VALID_BACKUP_SOURCE_UNVERIFIED",
        "source": "MT5_COMMON_FILES_RISK_STATE_BACKUP",
        "source_instance_ref": source_instance_ref.strip(),
        "identity": {
            "account_login": snapshot.account_login,
            "magic_number": snapshot.magic_number,
            "scope_hash": snapshot.scope_hash,
        },
        "backup": {
            "filename": backup.backup_filename,
            "filename_time_local_epoch_unverified": backup.backup_timestamp_local_epoch,
            "snapshot_version": snapshot.version,
            "day_key": snapshot.day_key,
            "day_start_equity": snapshot.day_start_equity,
            "equity_peak": snapshot.equity_peak,
            "daily_lock": snapshot.daily_lock,
            "pre_reset_drawdown_lock": snapshot.drawdown_lock,
            "checksum_valid": snapshot.checksum_valid,
            "raw_sha256": snapshot.raw_sha256,
        },
        "time_basis": "IMPORT_TIME_ONLY_FILENAME_SUFFIX_IS_UNTRUSTED_LOCAL_CLOCK",
        "gfimac_ingestion": False,
        "mieds_eligible": False,
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "The backup filename suffix is TimeLocal, not UTC or authenticated capture time.",
            "Checksum and content validation do not authenticate the source terminal.",
            "This file does not prove backup retention, restore capability or current account state.",
            "The sidecar lock and terminal Global Variables are not included.",
            "The evidence cannot clear, set or alter any live trading risk lock.",
        ],
    }
    existing = journal.get_event(event_id)
    if existing is not None:
        if (
            existing.event_type == "research_artifact"
            and existing.subject_id == subject_id
            and existing.actor_ref == actor_ref.strip()
            and existing.payload == payload
        ):
            return existing
        raise IdempotencyConflict("MT5 RiskState backup identity conflicts with existing evidence")
    try:
        return journal.append(
            event_id=event_id, event_type="research_artifact",
            subject_id=subject_id, actor_ref=actor_ref.strip(),
            recorded_at_utc=imported_at_utc,
            idempotency_key=idempotency_key, payload=payload,
        )
    except IdempotencyConflict:
        raced = journal.get_event(event_id)
        if (
            raced is not None and raced.event_type == "research_artifact"
            and raced.subject_id == subject_id
            and raced.actor_ref == actor_ref.strip()
            and raced.payload == payload
        ):
            return raced
        raise


def record_mt5_risk_state_csv(
    journal: "Phase3Journal",
    path: str | Path,
    *,
    actor_ref: str,
    source_instance_ref: str,
    imported_at_utc: str,
    expected_account_login: str,
    expected_magic_number: int,
    expected_scope_hash: str,
) -> "StoredEvent":
    """Append one checksum-validated snapshot as audit-only Phase 3 evidence.

    Each distinct raw snapshot is a separate immutable observation. The source
    has no capture timestamp, so imported_at_utc records import time only and
    cannot establish when the broker state was current.
    """
    from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal, StoredEvent

    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")
    if (
        not isinstance(source_instance_ref, str)
        or not source_instance_ref.strip()
        or len(source_instance_ref) > 200
        or not source_instance_ref.isascii()
        or "|" in source_instance_ref
    ):
        raise ValueError("source_instance_ref_must_be_nonempty_ascii_scope_label")
    if not journal.verify():
        raise ValueError("phase3_journal_chain_invalid")
    audit = audit_mt5_risk_state_csv(
        path,
        expected_account_login=expected_account_login,
        expected_magic_number=expected_magic_number,
        expected_scope_hash=expected_scope_hash,
    )
    identity = [audit.account_login, str(audit.magic_number), audit.scope_hash, source_instance_ref.strip()]
    scope = hashlib.sha256(json.dumps(
        identity, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    subject_id = "mt5-risk-state-" + scope
    event_id = subject_id + "-" + audit.raw_sha256
    idempotency_key = "mt5-risk-state:" + scope + ":" + audit.raw_sha256
    payload = {
        "schema_version": "1",
        "artifact_type": "mt5_risk_state_snapshot",
        "disposition": "AUDIT_EVIDENCE_ONLY",
        "evidence_status": "CHECKSUM_VALID_SOURCE_UNVERIFIED",
        "source": "MT5_COMMON_FILES_RISK_STATE",
        "source_instance_ref": source_instance_ref.strip(),
        "identity": {
            "account_login": audit.account_login,
            "magic_number": audit.magic_number,
            "scope_hash": audit.scope_hash,
        },
        "snapshot": {
            "version": audit.version,
            "day_key": audit.day_key,
            "day_start_equity": audit.day_start_equity,
            "equity_peak": audit.equity_peak,
            "daily_lock": audit.daily_lock,
            "drawdown_lock": audit.drawdown_lock,
            "checksum_valid": audit.checksum_valid,
        },
        "raw_sha256": audit.raw_sha256,
        "time_basis": "IMPORT_TIME_ONLY_NO_SOURCE_CAPTURE_TIMESTAMP",
        "import_timestamp_semantics": "Phase 3 recorded_at_utc is first import time, not source capture time",
        "gfimac_ingestion": False,
        "mieds_eligible": False,
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Checksum validates internal file consistency, not source authenticity.",
            "Account login, Magic and scope hash are labels stored in the file.",
            "Broker server, account currency and source terminal are not independently authenticated.",
            "The sidecar lock file and terminal Global Variables are not included.",
            "No snapshot capture time exists; import time is not broker-state time.",
            "A later or earlier source state cannot be inferred from this file alone.",
            "This evidence cannot clear, set or alter any live trading risk lock.",
        ],
    }
    existing = journal.get_event(event_id)
    if existing is not None:
        if (
            existing.event_type == "research_artifact"
            and existing.subject_id == subject_id
            and existing.actor_ref == actor_ref.strip()
            and existing.payload == payload
        ):
            return existing
        raise IdempotencyConflict("MT5 RiskState snapshot identity conflicts with existing evidence")
    try:
        return journal.append(
            event_id=event_id,
            event_type="research_artifact",
            subject_id=subject_id,
            actor_ref=actor_ref.strip(),
            recorded_at_utc=imported_at_utc,
            idempotency_key=idempotency_key,
            payload=payload,
        )
    except IdempotencyConflict:
        raced = journal.get_event(event_id)
        if (
            raced is not None
            and raced.event_type == "research_artifact"
            and raced.subject_id == subject_id
            and raced.actor_ref == actor_ref.strip()
            and raced.payload == payload
        ):
            return raced
        raise
