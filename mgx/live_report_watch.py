"""Local polling loop: ingest stable MT5 CSV rows and refresh a JSON quote report.

No network calls, broker credentials, account reads or order functions.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import time

from mgx.live_reports import build_live_market_report
from mgx.market_data_ingest import ingest_mt5_csv
from mgx.phase3_runtime import Phase3Journal


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def _read_checkpoint(path: Path, csv_path: Path) -> tuple[int, int, dict[str, int] | None]:
    if not path.exists():
        return 0, 0, None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("checkpoint_object_required")
    if data.get("csv_path") != str(csv_path):
        raise ValueError("checkpoint_csv_path_mismatch")
    next_line, last_size = data.get("next_line"), data.get("last_size_bytes")
    if (isinstance(next_line, bool) or not isinstance(next_line, int) or next_line < 0
            or isinstance(last_size, bool) or not isinstance(last_size, int) or last_size < 0):
        raise ValueError("checkpoint_fields_invalid")
    identity = data.get("file_identity")
    if identity is not None:
        if (not isinstance(identity, dict)
                or any(isinstance(identity.get(key), bool)
                       or not isinstance(identity.get(key), int)
                       or identity.get(key) < 0 for key in ("device", "inode"))):
            raise ValueError("checkpoint_file_identity_invalid")
    return next_line, last_size, identity


def _read_stable_csv_snapshot(path: Path) -> tuple[bytes, dict[str, int]] | None:
    """Return one complete, unchanged CSV snapshot or None while a writer is active."""
    before = path.stat()
    content = path.read_bytes()
    after = path.stat()
    if (before.st_size != after.st_size or len(content) != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_dev != after.st_dev or before.st_ino != after.st_ino):
        return None
    # The collector writes complete newline-terminated CSV records. Do not
    # advance the checkpoint while the last record may still be in flight.
    if not content.endswith(b"\n"):
        return None
    return content, {"device": after.st_dev, "inode": after.st_ino}


def _validate_distinct_paths(csv_path: Path, journal_path: Path,
                             report_path: Path, checkpoint_path: Path) -> None:
    paths = {
        "csv": csv_path,
        "journal": journal_path,
        "report": report_path,
        "checkpoint": checkpoint_path,
    }
    resolved = {name: path.resolve() for name, path in paths.items()}
    names = list(resolved)
    for index, left in enumerate(names):
        for right in names[index + 1:]:
            if resolved[left] == resolved[right]:
                raise ValueError(f"output_path_collision:{left}:{right}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Continuously refresh local MGX quote reports from MT5 CSV.")
    parser.add_argument("--csv", required=True, help="MT5 collector CSV path.")
    parser.add_argument("--journal", required=True, help="Local Phase 3 SQLite journal path.")
    parser.add_argument("--report", required=True, help="Output JSON report path.")
    parser.add_argument("--checkpoint", required=True, help="Local checkpoint JSON path.")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--max-age-seconds", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.poll_seconds <= 60:
        parser.error("--poll-seconds must be between 1 and 60")
    if not 1 <= args.max_age_seconds <= 86400:
        parser.error("--max-age-seconds must be between 1 and 86400")

    csv_path = Path(args.csv).expanduser().resolve()
    journal_path = Path(args.journal).expanduser().resolve()
    report_path = Path(args.report).expanduser().resolve()
    checkpoint_path = Path(args.checkpoint).expanduser().resolve()
    _validate_distinct_paths(csv_path, journal_path, report_path, checkpoint_path)
    journal = Phase3Journal(journal_path)
    next_line, previous_size, previous_identity = _read_checkpoint(checkpoint_path, csv_path)
    stable_size = None

    print("MGX local report watcher started; Ctrl+C stops it. No network or execution.", flush=True)
    try:
        while True:
            current_stat = csv_path.stat()
            size = current_stat.st_size
            current_identity = {"device": current_stat.st_dev, "inode": current_stat.st_ino}
            if previous_identity is not None and current_identity != previous_identity:
                raise RuntimeError("collector_csv_file_identity_changed_requires_operator_review")
            if size < previous_size:
                raise RuntimeError("collector_csv_shrank_or_was_rotated_checkpoint_reset_requires_operator_review")
            # Require stable size over two polls, then ingest an immutable
            # newline-terminated snapshot so a concurrent MT5 append cannot
            # turn a partial row into a permanently checkpointed rejection.
            if stable_size == size:
                snapshot_result = _read_stable_csv_snapshot(csv_path)
                if snapshot_result is None:
                    stable_size = None
                    time.sleep(args.poll_seconds)
                    continue
                snapshot, snapshot_identity = snapshot_result
                with tempfile.NamedTemporaryFile(
                    mode="wb", suffix=".csv", prefix="mgx-stable-", delete=False
                ) as snapshot_file:
                    snapshot_file.write(snapshot)
                    snapshot_path = Path(snapshot_file.name)
                try:
                    result = ingest_mt5_csv(
                        snapshot_path, journal, after_line=next_line, max_rows=10000
                    )
                finally:
                    snapshot_path.unlink(missing_ok=True)
                next_line = result.next_line
                previous_size = len(snapshot)
                previous_identity = snapshot_identity
                _atomic_json(checkpoint_path, {
                    "csv_path": str(csv_path),
                    "next_line": next_line,
                    "last_size_bytes": previous_size,
                    "file_identity": previous_identity,
                    "updated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "rows_seen_last_poll": result.rows_seen,
                    "quotes_accepted_last_poll": result.quotes_accepted,
                    "rows_rejected_last_poll": result.rows_rejected,
                })
                report = build_live_market_report(
                    journal,
                    now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    max_age_seconds=args.max_age_seconds,
                )
                report["ingestion"] = {
                    "mode": "LOCAL_POLLING",
                    "next_csv_data_row": next_line,
                    "rows_seen_last_poll": result.rows_seen,
                    "quotes_accepted_last_poll": result.quotes_accepted,
                    "rows_rejected_last_poll": result.rows_rejected,
                    "rejection_reasons_last_poll": list(result.rejection_reasons),
                }
                _atomic_json(report_path, report)
                stable_size = None
            else:
                stable_size = size
            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        print("MGX local report watcher stopped by operator.", flush=True)
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"MGX local report watcher stopped safely: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
