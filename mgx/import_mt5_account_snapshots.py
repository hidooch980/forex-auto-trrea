"""Explicit local import of MT5 account snapshot JSONL into MGX."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import stat
from typing import Any

from mgx.mt5_snapshot_ingest import ingest_mt5_account_snapshots
from mgx.mt5_snapshot_trust_store import load_mt5_snapshot_trust_keyring
from mgx.phase3_runtime import Phase3Journal


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("attestation_file_duplicate_json_key")
        result[key] = value
    return result


def _load_attestations(path_text: str) -> dict[str, dict[str, Any]]:
    path = Path(path_text).expanduser()
    if path.is_symlink():
        raise ValueError("attestation_file_must_not_be_symlink")
    try:
        info = path.stat()
    except OSError as exc:
        raise ValueError("attestation_file_unavailable") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_size > 16 * 1024 * 1024:
        raise ValueError("attestation_file_size_or_type_invalid")
    try:
        raw = path.read_bytes()
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError("attestation_file_size_or_type_invalid")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("attestation_file_json_invalid") from exc
    if not isinstance(value, dict) or not value:
        raise ValueError("attestation_file_must_be_nonempty_snapshot_id_map")
    if any(not isinstance(key, str) or not isinstance(item, dict) for key, item in value.items()):
        raise ValueError("attestation_file_entries_invalid")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import validated read-only MT5 account snapshots into the MGX local journal."
    )
    parser.add_argument("--jsonl", required=True, help="Path to MT5 account snapshot JSONL.")
    parser.add_argument("--journal", required=True, help="Existing MGX Phase 3 SQLite journal.")
    parser.add_argument("--core-instance-id", required=True, help="Stable local MGX Core instance identifier.")
    parser.add_argument("--actor-ref", default="mt5-local-snapshot-importer",
                        help="Audit attribution label; not an authenticated identity.")
    parser.add_argument("--max-rows", type=int, default=10000)
    parser.add_argument("--attestations-json",
                        help="Optional JSON object mapping snapshot_id to its signed attestation.")
    parser.add_argument("--trust-keyring-json",
                        help="External local-only trust keyring JSON; never commit this file.")
    parser.add_argument("--expected-device-id", help="Provisioned device identity expected by the operator.")
    parser.add_argument("--expected-identity-epoch", help="Provisioned identity epoch expected by the operator.")
    args = parser.parse_args(argv)

    attestation_args = (
        args.attestations_json, args.trust_keyring_json,
        args.expected_device_id, args.expected_identity_epoch,
    )
    if any(value is not None for value in attestation_args) and not all(
        value is not None for value in attestation_args
    ):
        parser.error(
            "--attestations-json, --trust-keyring-json, --expected-device-id and "
            "--expected-identity-epoch must be supplied together"
        )

    ingest_options: dict[str, Any] = {}
    if args.attestations_json is not None:
        attestations = _load_attestations(args.attestations_json)
        resolver, _key_count = load_mt5_snapshot_trust_keyring(args.trust_keyring_json)
        ingest_options = {
            "attestations_by_snapshot_id": attestations,
            "attestation_key_resolver": resolver,
            "expected_device_id": args.expected_device_id,
            "expected_identity_epoch": args.expected_identity_epoch,
        }

    journal = Phase3Journal(args.journal)
    result = ingest_mt5_account_snapshots(
        args.jsonl, journal, core_instance_id=args.core_instance_id,
        actor_ref=args.actor_ref, max_rows=args.max_rows, **ingest_options,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
    return 0 if result.rows_seen > 0 and result.rows_rejected == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
