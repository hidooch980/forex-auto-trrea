"""Offline, read-only reconciliation of an MT5 financial deal journal and export."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from mgx.mt5_history_coverage import summarize_history_coverage
from mgx.mt5_normalization_evidence import (
    NormalizationEvidenceError, verify_normalized_mt5_export,
)

LEDGER_FIELDS = (
    "sequence", "account", "server", "currency", "deal", "order", "position",
    "symbol", "magic", "deal_type", "entry", "reason", "volume", "price",
    "profit", "commission", "swap", "fee", "time_msc", "deal_time",
    "comment", "previous_hash", "record_hash",
)
BROKER_FIELDS = (
    "account", "server", "currency", "deal", "order", "position", "symbol", "magic", "deal_type", "entry",
    "reason", "volume", "price", "profit", "commission", "swap", "fee",
    "time_msc", "deal_time", "comment",
)
NUMERIC_FIELDS = {"volume", "price", "profit", "commission", "swap", "fee"}
PAYLOAD_FIELDS = LEDGER_FIELDS[:-2]
GENESIS = "GENESIS"


def _digest(row: dict[str, str]) -> str:
    payload = "|".join(row[field] for field in PAYLOAD_FIELDS)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def _read_ledger(path: str | Path, account: str, server: str,
                 currency: str) -> tuple[dict[str, dict[str, str]], str]:
    records: dict[str, dict[str, str]] = {}
    previous = GENESIS
    try:
        stream = Path(path).open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise ValueError("ledger_file_unreadable") from exc
    with stream:
        reader = csv.reader(stream)
        for line, values in enumerate(reader, 1):
            if len(values) != len(LEDGER_FIELDS):
                raise ValueError(f"ledger_line_{line}_column_count_invalid")
            row = dict(zip(LEDGER_FIELDS, values))
            if row["account"] != account or row["server"] != server or row["currency"] != currency:
                raise ValueError(f"ledger_line_{line}_account_scope_mismatch")
            if not row["sequence"].isdigit() or int(row["sequence"]) != line:
                raise ValueError(f"ledger_line_{line}_sequence_invalid")
            ticket = row["deal"]
            if not ticket.isdigit() or int(ticket) <= 0 or ticket in records:
                raise ValueError(f"ledger_line_{line}_deal_ticket_invalid_or_duplicate")
            if not row["time_msc"].isdigit() or int(row["time_msc"]) <= 0:
                raise ValueError(f"ledger_line_{line}_time_msc_invalid")
            if row["deal_time"] == "" or row["previous_hash"] != previous:
                raise ValueError(f"ledger_line_{line}_chain_link_invalid")
            if row["record_hash"] != _digest(row):
                raise ValueError(f"ledger_line_{line}_hash_mismatch")
            for field in NUMERIC_FIELDS:
                try:
                    value = Decimal(row[field])
                except InvalidOperation as exc:
                    raise ValueError(f"ledger_line_{line}_{field}_invalid") from exc
                if not value.is_finite():
                    raise ValueError(f"ledger_line_{line}_{field}_non_finite")
            records[ticket] = row
            previous = row["record_hash"]
    return records, previous


def _read_broker_export(path: str | Path, account: str, server: str,
                        currency: str) -> dict[str, dict[str, str]]:
    try:
        stream = Path(path).open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise ValueError("broker_export_unreadable") from exc
    records: dict[str, dict[str, str]] = {}
    with stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or tuple(reader.fieldnames) != BROKER_FIELDS:
            raise ValueError("broker_export_schema_mismatch")
        for line, raw in enumerate(reader, 2):
            row = {field: (raw.get(field) or "").strip() for field in BROKER_FIELDS}
            if row["account"] != account or row["server"] != server or row["currency"] != currency:
                raise ValueError(f"broker_export_line_{line}_account_scope_mismatch")
            ticket = row["deal"]
            if not ticket.isdigit() or int(ticket) <= 0 or ticket in records:
                raise ValueError(f"broker_export_line_{line}_deal_ticket_invalid_or_duplicate")
            if not row["time_msc"].isdigit() or int(row["time_msc"]) <= 0 or not row["deal_time"]:
                raise ValueError(f"broker_export_line_{line}_time_invalid")
            for field in NUMERIC_FIELDS:
                try:
                    value = Decimal(row[field])
                except InvalidOperation as exc:
                    raise ValueError(f"broker_export_line_{line}_{field}_invalid") from exc
                if not value.is_finite():
                    raise ValueError(f"broker_export_line_{line}_{field}_non_finite")
            records[ticket] = row
    return records


def _file_sha256_and_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
    except OSError as exc:
        raise ValueError("broker_export_unreadable") from exc
    return digest.hexdigest(), size


def _same_value(field: str, left: str, right: str) -> bool:
    if field in NUMERIC_FIELDS:
        try:
            return Decimal(left) == Decimal(right)
        except InvalidOperation:
            return False
    return left == right


def reconcile_financial_deals(
    ledger_path: str | Path,
    broker_export_path: str | Path,
    *,
    account: str,
    server: str,
    currency: str,
    broker_export_complete: bool = False,
    normalization_evidence_root: str | Path | None = None,
    normalization_manifest_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compare two operator-provided files. Never writes to either source file."""
    if not account.strip() or not server.strip() or not currency.strip():
        raise ValueError("account_server_currency_required")
    if (normalization_evidence_root is None) != (normalization_manifest_path is None):
        raise ValueError("normalization_evidence_root_and_manifest_must_be_supplied_together")
    source_evidence = None
    if normalization_manifest_path is not None:
        try:
            source_evidence = verify_normalized_mt5_export(
                normalization_evidence_root, normalization_manifest_path
            )
        except NormalizationEvidenceError as exc:
            raise ValueError(f"normalization_evidence_invalid:{exc}") from exc
        evidence_scope = source_evidence["scope"]
        if any(evidence_scope[key] != value for key, value in {
            "account": account, "server": server, "currency": currency
        }.items()):
            raise ValueError("normalization_evidence_account_scope_mismatch")
        supplied_hash, supplied_size = _file_sha256_and_size(Path(broker_export_path))
        if supplied_hash != source_evidence["normalized_sha256"] or supplied_size != source_evidence["normalized_size_bytes"]:
            raise ValueError("broker_csv_does_not_match_archived_normalized_evidence")
    ledger, ledger_head = _read_ledger(ledger_path, account, server, currency)
    broker = _read_broker_export(broker_export_path, account, server, currency)
    ledger_tickets, broker_tickets = set(ledger), set(broker)
    missing_from_ledger = sorted(broker_tickets - ledger_tickets, key=int)
    absent_from_export = sorted(ledger_tickets - broker_tickets, key=int)
    conflicts: list[dict[str, Any]] = []
    matched = 0
    for ticket in sorted(ledger_tickets & broker_tickets, key=int):
        differing = [
            field for field in BROKER_FIELDS
            if not _same_value(field, ledger[ticket][field], broker[ticket][field])
        ]
        if differing:
            conflicts.append({"deal": ticket, "fields": differing})
        else:
            matched += 1
    time_coverage = None
    if source_evidence is not None:
        period = source_evidence["scope"]
        time_coverage = summarize_history_coverage(
            (row["deal_time"] for row in broker.values()),
            period["period_start"], period["period_end"],
        )
    mismatch = bool(missing_from_ledger or absent_from_export or conflicts)
    if mismatch:
        status = "MISMATCH"
    elif broker_export_complete:
        status = "MATCHED_OPERATOR_ATTESTED_EXPORT"
    else:
        status = "MATCHED_EXPORT_COMPLETENESS_UNVERIFIED"
    return {
        "schema": "mgx.mt5-financial-reconciliation.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": status,
        "execution_allowed": False,
        "source_mode": "OFFLINE_OPERATOR_SUPPLIED_FILES",
        "scope": {"account": account, "server": server, "currency": currency},
        "counts": {
            "ledger_deals": len(ledger), "broker_export_deals": len(broker),
            "matched_deals": matched, "missing_from_ledger": len(missing_from_ledger),
            "absent_from_broker_export": len(absent_from_export),
            "conflicting_deals": len(conflicts),
        },
        "missing_from_ledger": missing_from_ledger,
        "absent_from_broker_export": absent_from_export,
        "conflicts": conflicts,
        "ledger_head_sha256": ledger_head,
        "time_coverage": time_coverage or {
            "status": "NOT_ASSESSED",
            "limitation": "Raw-to-normalized provenance with declared period was not supplied.",
        },
        "source_evidence": ({
            "status": "LINKED_AND_HASH_VERIFIED",
            "raw_manifest_ref": source_evidence["raw_manifest_ref"],
            "raw_sha256": source_evidence["raw_sha256"],
            "normalized_export_ref": source_evidence["normalized_export_ref"],
            "normalized_sha256": source_evidence["normalized_sha256"],
            "normalized_size_bytes": source_evidence["normalized_size_bytes"],
            "mapping_version": source_evidence["transformation"]["mapping_version"],
            "transformation_description": source_evidence["transformation"]["transformation_description"],
            "operator_label": source_evidence["transformation"]["operator_label"],
            "transformed_at": source_evidence["transformation"]["transformed_at"],
            "source_authenticity": source_evidence["source_authenticity"],
            "source_completeness": source_evidence["source_completeness"],
            "mapping_accuracy": source_evidence["mapping_accuracy"],
        } if source_evidence else {
            "status": "NOT_PROVIDED",
            "limitation": "No raw-to-normalized provenance manifest was supplied.",
        }),
        "broker_export_completeness": (
            "OPERATOR_ASSERTED" if broker_export_complete else "NOT_VERIFIED"
        ),
        "limitations": [
            "The tool compares only the supplied export; it does not contact MT5 or a broker.",
            "A ledger deal absent from the export may mean the export is incomplete, not that the deal is invalid.",
            "Completeness is an operator assertion and is not cryptographically authenticated.",
            "The normalized export must preserve original broker values and account/server/currency scope.",
            "This report does not calculate balance, equity, converted P/L, or trade-level allocations.",
        ],
    }


def _write_json_atomic(path: str | Path, payload: dict[str, Any]) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger-csv", required=True, help="Local MGX_FINANCIAL_DEALS CSV")
    parser.add_argument("--broker-csv", required=True, help="Normalized MT5 deals export CSV")
    parser.add_argument("--account", required=True, help="MT5 account login as text")
    parser.add_argument("--server", required=True, help="Exact MT5 server name")
    parser.add_argument("--currency", required=True, help="MT5 account currency")
    parser.add_argument("--output", required=True, help="JSON report output path")
    parser.add_argument("--normalization-evidence-root", help="Local evidence root containing raw and normalized export archives")
    parser.add_argument("--normalization-manifest", help="Normalized-export manifest path relative to evidence root")
    parser.add_argument(
        "--confirm-broker-export-complete", action="store_true",
        help="Operator attests that the supplied broker export covers the intended scope",
    )
    args = parser.parse_args()
    report = reconcile_financial_deals(
        args.ledger_csv, args.broker_csv, account=args.account, server=args.server,
        currency=args.currency, broker_export_complete=args.confirm_broker_export_complete,
        normalization_evidence_root=args.normalization_evidence_root,
        normalization_manifest_path=args.normalization_manifest,
    )
    _write_json_atomic(args.output, report)
    print(json.dumps({
        "output": str(Path(args.output).expanduser()),
        "status": report["status"], "counts": report["counts"],
        "execution_allowed": False,
    }, ensure_ascii=False))
    return 0 if report["status"].startswith("MATCHED") else 2


if __name__ == "__main__":
    raise SystemExit(main())
