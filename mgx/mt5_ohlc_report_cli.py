"""Command-line builder for local MGX closed-OHLC reports."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from mgx.mt5_ohlc_ingest import build_reports_from_closed_ohlc_csv
from mgx.mtf_candle_context import build_multi_timeframe_candle_context


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, help="Local MT5 closed_ohlc_v2.csv path")
    parser.add_argument("--output", required=True, help="Local JSON report output path")
    parser.add_argument("--max-age-seconds", type=int, default=7200)
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    reports = build_reports_from_closed_ohlc_csv(
        args.csv, as_of_utc=now, max_candle_age_seconds=args.max_age_seconds
    )
    if not reports:
        raise ValueError("ohlc_csv_contains_no_candle_groups")
    payload = {
        "report_type": "MGX_CLOSED_OHLC_REPORT_BUNDLE",
        "generated_at_utc": now,
        "report_count": len(reports),
        "reports": reports,
        "multi_timeframe_candle_context": build_multi_timeframe_candle_context(reports),
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
    }
    target = Path(args.output).expanduser()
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
    print(json.dumps({
        "output": str(target), "reports": len(reports),
        "groups": [{"broker_server_id": r["broker_server_id"],
                    "terminal_instance_id": r["terminal_instance_id"],
                    "identity_status": r["identity_status"],
                    "symbol": r["symbol"], "timeframe": r["timeframe"],
                    "quality": r["data_quality"], "candles": r["candle_count"],
                    "patterns": r["candlestick_pattern_count"],
                    "trade_signal": r["trade_signal"]} for r in reports],
        "execution_allowed": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
