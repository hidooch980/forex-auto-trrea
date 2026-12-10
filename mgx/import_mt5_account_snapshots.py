"""Explicit local import of MT5 account snapshot JSONL into MGX."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json

from mgx.mt5_snapshot_ingest import ingest_mt5_account_snapshots
from mgx.phase3_runtime import Phase3Journal


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import validated read-only MT5 account snapshots into the MGX local journal."
    )
    parser.add_argument("--jsonl", required=True, help="Path to MT5 account snapshot JSONL.")
    parser.add_argument("--journal", required=True, help="Existing MGX Phase 3 SQLite journal.")
    parser.add_argument("--core-instance-id", required=True, help="Stable local MGX Core instance identifier.")
    parser.add_argument("--actor-ref", default="mt5-local-snapshot-importer",
                        help="Audit attribution label; not an authenticated identity.")
    parser.add_argument("--max-rows", type=int, default=10000)
    args = parser.parse_args()

    journal = Phase3Journal(args.journal)
    result = ingest_mt5_account_snapshots(
        args.jsonl, journal, core_instance_id=args.core_instance_id,
        actor_ref=args.actor_ref, max_rows=args.max_rows,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
    return 0 if result.rows_seen > 0 and result.rows_rejected == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
