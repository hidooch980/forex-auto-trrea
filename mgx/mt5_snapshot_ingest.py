"""Strict, read-only ingestion of MT5 account snapshots into MGX's local journal.

This is an offline file importer. It is not a transport, identity provider,
authentication mechanism, live daemon, or trading/execution interface.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import stat
from typing import Any, Callable, Mapping
from uuid import NAMESPACE_URL, uuid5

from mgx.phase3_runtime import Phase3Journal, IdempotencyConflict
from mgx.contracts.mt5_snapshot_attestation import verify_mt5_snapshot_attestation


TOP_KEYS = {
    "contract_version", "record_type", "snapshot_id", "sequence",
    "observed_at_utc", "broker_server_id", "terminal_instance_id",
    "account_fingerprint", "account_mode", "margin_mode", "account_currency",
    "balance", "equity", "free_margin", "margin_level_percent",
    "positions_count", "positions", "data_quality", "trust_status",
    "execution_authority",
}
POSITION_KEYS = {
    "position_identifier", "symbol", "side", "volume", "open_price",
    "current_price", "stop_loss", "take_profit", "profit_account_currency",
    "magic_number",
}
_UUID = re.compile(r"^[A-Fa-f0-9-]{36}$")
_HEX64 = re.compile(r"^[A-Fa-f0-9]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
_SERVER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .:_-]{1,127}$")
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,31}$")
_INT = re.compile(r"^[1-9][0-9]{0,17}$")


@dataclass(frozen=True)
class SnapshotIngestResult:
    rows_seen: int
    rows_accepted: int
    rows_rejected: int
    source_sha256: str
    receipt: dict[str, Any]
    rejection_reasons: tuple[str, ...]


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous JSON objects instead of silently accepting the last key."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("json_duplicate_object_key")
        result[key] = value
    return result


def _utc(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value
    ):
        raise ValueError("observed_at_utc_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("observed_at_utc_invalid") from exc
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _number(value: Any, field: str, *, minimum: float | None = None,
            exclusive_minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field}_must_be_numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field}_must_be_finite")
    if minimum is not None and number < minimum:
        raise ValueError(f"{field}_below_minimum")
    if exclusive_minimum is not None and number <= exclusive_minimum:
        raise ValueError(f"{field}_below_exclusive_minimum")
    return number


def validate_snapshot(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != TOP_KEYS:
        raise ValueError("snapshot_fields_must_match_v1_exactly")
    if data["contract_version"] != "1.0" or data["record_type"] != "MT5_ACCOUNT_SNAPSHOT":
        raise ValueError("snapshot_contract_or_record_type_invalid")
    if not isinstance(data["snapshot_id"], str) or not _UUID.fullmatch(data["snapshot_id"]):
        raise ValueError("snapshot_id_invalid")
    if not isinstance(data["sequence"], str) or not _INT.fullmatch(data["sequence"]):
        raise ValueError("sequence_invalid")
    _utc(data["observed_at_utc"])
    if not isinstance(data["broker_server_id"], str) or not _SERVER.fullmatch(data["broker_server_id"]):
        raise ValueError("broker_server_id_invalid")
    if not isinstance(data["terminal_instance_id"], str) or not _ID.fullmatch(data["terminal_instance_id"]):
        raise ValueError("terminal_instance_id_invalid")
    if not isinstance(data["account_fingerprint"], str) or not _HEX64.fullmatch(data["account_fingerprint"]):
        raise ValueError("account_fingerprint_invalid")
    if data["account_mode"] not in {"DEMO", "REAL", "CONTEST", "UNKNOWN"}:
        raise ValueError("account_mode_invalid")
    if data["margin_mode"] not in {"HEDGING", "NETTING", "EXCHANGE", "UNKNOWN"}:
        raise ValueError("margin_mode_invalid")
    if not isinstance(data["account_currency"], str) or not re.fullmatch(r"[A-Z]{3,8}", data["account_currency"]):
        raise ValueError("account_currency_invalid")
    for field in ("balance", "equity", "free_margin"):
        _number(data[field], field, minimum=0)
    margin_level = data["margin_level_percent"]
    if margin_level is not None:
        _number(margin_level, "margin_level_percent", minimum=0)
    positions = data["positions"]
    if not isinstance(positions, list) or isinstance(data["positions_count"], bool) or not isinstance(data["positions_count"], int):
        raise ValueError("positions_shape_invalid")
    if data["positions_count"] != len(positions):
        raise ValueError("positions_count_mismatch")
    for position in positions:
        if not isinstance(position, dict) or set(position) != POSITION_KEYS:
            raise ValueError("position_fields_invalid")
        if not isinstance(position["position_identifier"], str) or not re.fullmatch(r"[1-9][0-9]{0,19}", position["position_identifier"]):
            raise ValueError("position_identifier_invalid")
        if not isinstance(position["symbol"], str) or not _SYMBOL.fullmatch(position["symbol"]):
            raise ValueError("position_symbol_invalid")
        if position["side"] not in {"BUY", "SELL", "UNKNOWN"}:
            raise ValueError("position_side_invalid")
        _number(position["volume"], "position_volume", exclusive_minimum=0)
        _number(position["open_price"], "position_open_price", exclusive_minimum=0)
        _number(position["current_price"], "position_current_price", exclusive_minimum=0)
        for field in ("stop_loss", "take_profit"):
            if position[field] is not None:
                _number(position[field], field, minimum=0)
        _number(position["profit_account_currency"], "position_profit")
        if not isinstance(position["magic_number"], str) or not re.fullmatch(r"[0-9]{1,20}", position["magic_number"]):
            raise ValueError("position_magic_number_invalid")
    if data["data_quality"] not in {"VALID", "STALE", "INVALID", "CONFLICTED", "UNVERIFIED"}:
        raise ValueError("data_quality_invalid")
    if data["trust_status"] != "UNVERIFIED" or data["execution_authority"] != "MGX_CORE_ONLY":
        raise ValueError("snapshot_authority_fields_invalid")
    return data


def ingest_mt5_account_snapshots(
    jsonl_path: str | Path,
    journal: Phase3Journal,
    *,
    core_instance_id: str,
    actor_ref: str = "mt5-local-snapshot-importer",
    max_rows: int = 10000,
    attestations_by_snapshot_id: Mapping[str, Mapping[str, Any]] | None = None,
    attestation_key_resolver: Callable[[str, str, str], bytes | None] | None = None,
    expected_device_id: str | None = None,
    expected_identity_epoch: str | None = None,
) -> SnapshotIngestResult:
    if not isinstance(core_instance_id, str) or not _ID.fullmatch(core_instance_id):
        raise ValueError("core_instance_id_invalid")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 10000:
        raise ValueError("max_rows_must_be_between_1_and_10000")
    attestation_options = (attestations_by_snapshot_id, attestation_key_resolver,
                           expected_device_id, expected_identity_epoch)
    if any(value is not None for value in attestation_options):
        if (not isinstance(attestations_by_snapshot_id, Mapping)
                or not callable(attestation_key_resolver)
                or not isinstance(expected_device_id, str) or not _ID.fullmatch(expected_device_id)
                or not isinstance(expected_identity_epoch, str) or not _ID.fullmatch(expected_identity_epoch)):
            raise ValueError("attestation_configuration_incomplete")
    if not journal.verify():
        raise ValueError("phase3_journal_chain_invalid")
    path = Path(jsonl_path)
    try:
        file_info = path.lstat()
    except OSError as exc:
        raise ValueError("snapshot_file_unavailable") from exc
    if stat.S_ISLNK(file_info.st_mode):
        raise ValueError("snapshot_file_symlink_not_allowed")
    if not stat.S_ISREG(file_info.st_mode):
        raise ValueError("snapshot_file_must_be_regular")
    if file_info.st_size > 64 * 1024 * 1024:
        raise ValueError("snapshot_file_exceeds_64_mib_limit")
    raw = path.read_bytes()
    source_hash = hashlib.sha256(raw).hexdigest()
    nonempty_lines = [line for line in raw.splitlines() if line.strip()]
    if len(nonempty_lines) > max_rows:
        raise ValueError("snapshot_batch_exceeds_max_rows")
    if attestations_by_snapshot_id is not None:
        if any(not isinstance(key, str) for key in attestations_by_snapshot_id):
            raise ValueError("attestation_snapshot_ids_invalid")
        batch_snapshot_ids = set()
        for raw_line in nonempty_lines:
            try:
                candidate = json.loads(raw_line, object_pairs_hook=_reject_duplicate_json_keys)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(candidate, dict) and isinstance(candidate.get("snapshot_id"), str):
                batch_snapshot_ids.add(candidate["snapshot_id"])
        if set(attestations_by_snapshot_id) - batch_snapshot_ids:
            raise ValueError("attestation_snapshot_id_not_in_batch")
    rows_seen = rows_accepted = rows_rejected = 0
    reasons: list[str] = []
    checkpoint = "0"
    seen_keys: dict[str, str] = {}
    # Rebuild durable per-account/terminal sequence heads from the append-only
    # journal. The CLI is an offline single-writer importer; this prevents an
    # older snapshot from being accepted by a later invocation after restart.
    persisted_heads: dict[str, int] = {}
    cursor = 0
    while True:
        page = journal.list_events(after_sequence=cursor, limit=1000)
        if not page:
            break
        for event in page:
            if event.event_type != "account_twin_snapshot":
                continue
            payload = event.payload
            terminal = payload.get("terminal_instance_id")
            fingerprint = payload.get("account_fingerprint")
            sequence_value = payload.get("sequence")
            if isinstance(terminal, str) and isinstance(fingerprint, str):
                try:
                    head = int(sequence_value)
                except (TypeError, ValueError):
                    continue
                identity_key = hashlib.sha256(
                    f"{terminal}:{fingerprint}".encode("utf-8")
                ).hexdigest()
                persisted_heads[identity_key] = max(
                    persisted_heads.get(identity_key, 0), head
                )
        cursor = page[-1].sequence
        if len(page) < 1000:
            break
    received = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    for line_number, raw_line in enumerate(raw.splitlines(), start=1):
        if not raw_line.strip():
            continue
        rows_seen += 1
        if len(raw_line) > 1024 * 1024:
            rows_rejected += 1
            reasons.append(f"line_{line_number}:snapshot_line_exceeds_1_mib_limit")
            continue
        line_hash = hashlib.sha256(raw_line).hexdigest()
        try:
            data = validate_snapshot(json.loads(raw_line, object_pairs_hook=_reject_duplicate_json_keys))
            observed = _utc(data["observed_at_utc"])
            sequence = int(data["sequence"])
            identity = hashlib.sha256(
                f'{data["terminal_instance_id"]}:{data["account_fingerprint"]}'.encode("utf-8")
            ).hexdigest()
            prior = seen_keys.get(identity)
            if prior is not None and sequence <= int(prior):
                raise ValueError("sequence_not_strictly_increasing_in_batch")
            durable_head = persisted_heads.get(identity, 0)
            if sequence < durable_head:
                raise ValueError("sequence_older_than_persisted_journal_head")
            seen_keys[identity] = data["sequence"]
            attestation_metadata = None
            if attestations_by_snapshot_id is not None:
                attestation = attestations_by_snapshot_id.get(data["snapshot_id"])
                if attestation is None:
                    raise ValueError("snapshot_attestation_missing")
                verified = verify_mt5_snapshot_attestation(
                    attestation, data, key_resolver=attestation_key_resolver,
                    expected_device_id=expected_device_id,
                    expected_identity_epoch=expected_identity_epoch,
                    expected_terminal_instance_id=data["terminal_instance_id"],
                    expected_account_fingerprint=data["account_fingerprint"],
                )
                nonce_hash = hashlib.sha256(attestation["nonce"].encode("ascii")).hexdigest()
                nonce_scope = hashlib.sha256(
                    f'{attestation["device_id"]}:{attestation["identity_epoch"]}:{nonce_hash}'.encode("utf-8")
                ).hexdigest()
                nonce_key = f"mt5-attestation-nonce:{nonce_scope}"
                # Consume the nonce before accepting the snapshot. A crash here burns it safely.
                journal.append(
                    event_id=f'mt5-attestation-nonce-{nonce_scope}',
                    event_type="security_event", subject_id=attestation["device_id"],
                    actor_ref=actor_ref,
                    recorded_at_utc=datetime.fromisoformat(
                        attestation["issued_at_utc"].replace("Z", "+00:00")
                    ).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    idempotency_key=nonce_key,
                    payload={
                        "event": "MT5_SNAPSHOT_ATTESTATION_NONCE_CONSUMED",
                        "device_id": attestation["device_id"],
                        "identity_epoch": attestation["identity_epoch"],
                        "terminal_instance_id": attestation["terminal_instance_id"],
                        "account_fingerprint": attestation["account_fingerprint"],
                        "attestation_id": attestation["attestation_id"],
                        "key_id": attestation["key_id"], "nonce_sha256": nonce_hash,
                        "snapshot_sha256": verified["snapshot_sha256"],
                        "sequence": str(verified["sequence"]),
                        "verification_status": "MAC_VERIFIED",
                        "authorization_status": "NOT_AUTHORIZED", "execution_allowed": False,
                    },
                )
                attestation_metadata = {
                    "verification_status": "MAC_VERIFIED",
                    "authorization_status": "NOT_AUTHORIZED",
                    "attestation_id": verified["attestation_id"],
                    "device_id": verified["device_id"],
                    "identity_epoch": verified["identity_epoch"], "key_id": verified["key_id"],
                    "nonce_sha256": nonce_hash, "snapshot_sha256": verified["snapshot_sha256"],
                    "execution_allowed": False,
                }
            event_key = f'mt5-snapshot:{identity}:{data["sequence"]}'
            event_payload = {
                "contract_version": "1.0",
                "snapshot_id": data["snapshot_id"],
                "source_sha256": line_hash,
                "sequence": data["sequence"],
                "observed_at_utc": observed,
                "broker_server_id": data["broker_server_id"],
                "terminal_instance_id": data["terminal_instance_id"],
                "account_fingerprint": data["account_fingerprint"],
                "account_mode": data["account_mode"],
                "margin_mode": data["margin_mode"],
                "account_currency": data["account_currency"],
                "balance": data["balance"], "equity": data["equity"],
                "free_margin": data["free_margin"],
                "margin_level_percent": data["margin_level_percent"],
                "positions_count": data["positions_count"],
                "positions": data["positions"],
                "source_data_quality": data["data_quality"],
                "effective_trust_status": "UNVERIFIED",
                "execution_authority": "MGX_CORE_ONLY",
            }
            if attestation_metadata is not None:
                event_payload["attestation"] = attestation_metadata
            journal.append(
                event_id=f'mt5-snapshot-{hashlib.sha256(event_key.encode()).hexdigest()[:32]}',
                event_type="account_twin_snapshot",
                subject_id=f'{data["account_fingerprint"]}:{data["terminal_instance_id"]}',
                actor_ref=actor_ref,
                recorded_at_utc=observed,
                idempotency_key=event_key,
                payload=event_payload,
                monotonic_scope=f'{data["account_fingerprint"]}:{data["terminal_instance_id"]}',
                monotonic_sequence=sequence,
            )
            rows_accepted += 1
            checkpoint = data["sequence"]
        except (ValueError, TypeError, json.JSONDecodeError, IdempotencyConflict) as exc:
            rows_rejected += 1
            reasons.append(f"line_{line_number}:{str(exc) or 'snapshot_invalid'}")

    if rows_seen == 0:
        reasons.append("empty_snapshot_batch")
    status = "REJECTED" if rows_seen == 0 or rows_accepted == 0 else ("ACCEPTED" if rows_rejected == 0 else "QUARANTINED")
    source_snapshot_id = str(uuid5(NAMESPACE_URL, f"mgx-mt5-source-batch:{source_hash}"))
    if rows_seen == 1:
        try:
            only = json.loads(next(line for line in raw.splitlines() if line.strip()), object_pairs_hook=_reject_duplicate_json_keys)
            candidate = only.get("snapshot_id") if isinstance(only, dict) else None
            if isinstance(candidate, str) and _UUID.fullmatch(candidate):
                source_snapshot_id = candidate
        except (StopIteration, json.JSONDecodeError, ValueError):
            pass
    if len(seen_keys) > 1:
        checkpoint = "0"  # A single scalar checkpoint cannot represent multiple account streams.
    receipt_id = str(uuid5(NAMESPACE_URL, f"mgx-mt5-receipt:{source_hash}:{core_instance_id}"))
    receipt = {
        "contract_version": "1.0", "record_type": "MT5_INGEST_RECEIPT",
        "receipt_id": receipt_id, "source_snapshot_id": source_snapshot_id,
        "source_sha256": source_hash, "received_at_utc": received,
        "core_instance_id": core_instance_id, "status": status,
        "rows_seen": rows_seen, "rows_accepted": rows_accepted,
        "rows_rejected": rows_rejected, "checkpoint_sequence": checkpoint,
        "reason_codes": [re.sub(r"[^A-Z0-9_:-]", "_", reason.split(":", 1)[-1].upper())[:96] or "SNAPSHOT_INVALID" for reason in reasons],
        "trust_status": "UNVERIFIED", "execution_authority": "MGX_CORE_ONLY",
    }
    return SnapshotIngestResult(rows_seen, rows_accepted, rows_rejected, source_hash, receipt, tuple(reasons))
