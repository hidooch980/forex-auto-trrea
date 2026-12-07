"""Print a freshness-aware snapshot from the local MGX Phase 3 journal."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json

from mgx.live_reports import build_live_market_report
from mgx.phase3_runtime import Phase3Journal


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a local MT5 live quote snapshot report.")
    parser.add_argument("--journal", required=True, help="Path to local MGX SQLite journal.")
    parser.add_argument("--max-age-seconds", type=int, default=30)
    parser.add_argument("--output", help="Optional JSON output path; stdout is used when omitted.")
    args = parser.parse_args()
    report = build_live_market_report(
        Phase3Journal(args.journal),
        now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        max_age_seconds=args.max_age_seconds,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        from pathlib import Path
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(rendered, encoding="utf-8")
        temporary.replace(target)
    else:
        print(rendered, end="")
    return 0 if report["status"] == "LIVE_QUOTES_AVAILABLE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
