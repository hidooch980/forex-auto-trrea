"""Command-line entry point for explicit local MT5 CSV ingestion.

Example:
  python -m mgx.import_mt5_quotes --csv "C:/.../MQL5/Files/MGX/market_data/quotes.csv" --journal "./data/mgx.sqlite"
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json

from mgx.market_data_ingest import ingest_mt5_csv
from mgx.phase3_runtime import Phase3Journal


def main() -> int:
    parser = argparse.ArgumentParser(description="Import validated local MT5 quote CSV rows into the MGX Phase 3 journal.")
    parser.add_argument("--csv", required=True, help="Path to MT5 collector CSV file.")
    parser.add_argument("--journal", required=True, help="Path to local MGX SQLite journal.")
    parser.add_argument("--after-line", type=int, default=0, help="Previously processed data-row count, excluding header.")
    parser.add_argument("--max-rows", type=int, default=10000, help="Maximum rows to process (1..10000).")
    parser.add_argument("--actor-ref", default="mt5-local-collector", help="Audit attribution label; not an authenticated identity.")
    args = parser.parse_args()

    journal = Phase3Journal(args.journal)
    result = ingest_mt5_csv(
        args.csv, journal, actor_ref=args.actor_ref,
        after_line=args.after_line, max_rows=args.max_rows,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
    return 0 if result.rows_rejected == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
