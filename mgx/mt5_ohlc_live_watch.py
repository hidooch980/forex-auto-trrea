"""Local live-refresh loop for closed MT5 OHLC technical reports.

Reads only the local closed-bar CSV exporter. No network, broker account access,
news provider, order functions or execution authority.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from mgx.mt5_ohlc_ingest import build_reports_from_closed_ohlc_csv
from mgx.mtf_candle_context import build_multi_timeframe_candle_context


def _read_stable_snapshot(path: Path) -> tuple[bytes, tuple[int, int]] | None:
    before = path.stat()
    content = path.read_bytes()
    after = path.stat()
    if (before.st_size != after.st_size or len(content) != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_dev != after.st_dev or before.st_ino != after.st_ino
            or not content.endswith(b"\n")):
        return None
    return content, (after.st_dev, after.st_ino)


def _prefix_matches(path: Path, prefix_size: int, expected_sha256: str) -> bool:
    digest = hashlib.sha256()
    remaining = prefix_size
    with path.open("rb") as stream:
        while remaining:
            chunk = stream.read(min(1024 * 1024, remaining))
            if not chunk:
                return False
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest() == expected_sha256


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _bundle(csv_snapshot: Path, *, now_utc: str, max_age_seconds: int) -> dict:
    reports = build_reports_from_closed_ohlc_csv(
        csv_snapshot, as_of_utc=now_utc, max_candle_age_seconds=max_age_seconds
    )
    if not reports:
        raise ValueError("ohlc_csv_contains_no_candle_groups")
    quality_counts = {
        "valid_groups": sum(report["data_quality"] == "VALID" for report in reports),
        "stale_groups": sum(report["data_quality"] == "STALE" for report in reports),
        "gap_candidate_groups": sum(report["data_quality"] == "GAP_CANDIDATE" for report in reports),
        "conflicted_groups": sum(report["data_quality"] == "CONFLICTED" for report in reports),
    }
    valid_count = quality_counts["valid_groups"]
    return {
        "report_type": "MGX_LOCAL_LIVE_CLOSED_OHLC_ANALYSIS",
        "generated_at_utc": now_utc,
        "status": "LIVE_OHLC_ANALYSIS_AVAILABLE" if valid_count == len(reports) else "WAIT_DATA_QUALITY_REVIEW",
        "data_source": "LOCAL_MT5_CLOSED_OHLC_CSV",
        "reports": reports,
        "report_count": len(reports),
        "multi_timeframe_candle_context": build_multi_timeframe_candle_context(reports),
        "summary": {
            "symbol_timeframe_groups": len(reports),
            "fresh_groups": valid_count,
            **quality_counts,
            "trendlines": sum(len(report["trendlines"]) for report in reports),
            "support_resistance_candidates": sum(
                len(report["support_resistance_candidates"]) for report in reports
            ),
            "candlestick_patterns": sum(
                report["candlestick_pattern_count"] for report in reports
            ),
        },
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Analysis uses only explicitly closed bars in the local MT5 CSV.",
            "Any stale or unexplained interval gap requires review; no missing candle is synthesized.",
            "Gap candidates may reflect weekends, holidays or broker session closures; the watcher does not infer a trading calendar.",
            "Trendline and support/resistance outputs are candidates, not trade instructions.",
            "Multi-timeframe context covers candlestick-pattern direction only.",
            "No news, COT, options, order-flow, broker-account risk or trade execution is connected.",
            "The process runs only while this workstation, MT5 exporter and watcher remain active.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, help="Local MT5 closed_ohlc.csv path.")
    parser.add_argument("--output", required=True, help="Local JSON report output path.")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--max-age-seconds", type=int, default=7200)
    args = parser.parse_args()
    if not 1 <= args.poll_seconds <= 60:
        parser.error("--poll-seconds must be between 1 and 60")
    if not 1 <= args.max_age_seconds <= 604800:
        parser.error("--max-age-seconds must be between 1 and 604800")

    csv_path = Path(args.csv).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    if csv_path == output_path:
        parser.error("--csv and --output must be different paths")

    print("MGX local closed-OHLC analysis watcher started; Ctrl+C stops it.", flush=True)
    stable_size = None
    accepted_identity: tuple[int, int] | None = None
    accepted_size = 0
    accepted_prefix_sha256: str | None = None
    try:
        while True:
            stat = csv_path.stat()
            identity = (stat.st_dev, stat.st_ino)
            if accepted_identity is not None and identity != accepted_identity:
                raise RuntimeError("closed_ohlc_csv_identity_changed_requires_operator_review")
            if stat.st_size < accepted_size:
                raise RuntimeError("closed_ohlc_csv_shrank_requires_operator_review")
            if accepted_prefix_sha256 is not None and not _prefix_matches(
                csv_path, accepted_size, accepted_prefix_sha256
            ):
                raise RuntimeError("closed_ohlc_csv_existing_content_changed_requires_operator_review")
            if stable_size == stat.st_size:
                snapshot_result = _read_stable_snapshot(csv_path)
                if snapshot_result is None:
                    stable_size = None
                    time.sleep(args.poll_seconds)
                    continue
                snapshot, snapshot_identity = snapshot_result
                if accepted_identity is not None and snapshot_identity != accepted_identity:
                    raise RuntimeError("closed_ohlc_csv_identity_changed_requires_operator_review")
                # A header-only export is a normal startup state; wait for bars.
                if snapshot.count(b"\n") <= 1:
                    stable_size = None
                    time.sleep(args.poll_seconds)
                    continue
                with tempfile.NamedTemporaryFile(
                    mode="wb", suffix=".csv", prefix="mgx-ohlc-snapshot-", delete=False
                ) as stream:
                    stream.write(snapshot)
                    snapshot_path = Path(stream.name)
                try:
                    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                    payload = _bundle(
                        snapshot_path, now_utc=now, max_age_seconds=args.max_age_seconds
                    )
                    payload["watcher"] = {
                        "mode": "LOCAL_POLLING",
                        "source_snapshot_bytes": len(snapshot),
                        "source_snapshot_sha256": hashlib.sha256(snapshot).hexdigest(),
                    }
                    _atomic_json(output_path, payload)
                finally:
                    snapshot_path.unlink(missing_ok=True)
                accepted_identity = snapshot_identity
                accepted_size = len(snapshot)
                accepted_prefix_sha256 = hashlib.sha256(snapshot).hexdigest()
                stable_size = None
            else:
                stable_size = stat.st_size
            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        print("MGX local closed-OHLC analysis watcher stopped by operator.", flush=True)
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        import sys
        print(f"MGX OHLC watcher stopped safely: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
