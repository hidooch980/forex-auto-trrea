# MGX versioning and safe auto-updater

Status: source and offline tests only. No MetaEditor compile and no MT5 run was performed for this feature (G2 remains NOT RUN). The updater never enables execution.

## Three layers

| Layer | Source of truth | Mirrors |
|---|---|---|
| MGX release version (SemVer 2.0.0) | `MGX_VERSION` in `mgx/versioning.py` | `#define MGX_EA_VERSION` in `mt5/Experts/MGX_Risk_Manager.mq5` |
| Contract version | `MGX_CONTRACT_VERSION` in `mgx/versioning.py` | `CONTRACT_VERSION` in `mgx/ea_command_contract.py`, `#define MGX_CONTRACT_VERSION` in the EA |
| Channel | `demo-stable`, `canary` | manifest `channel` |

A parity test fails if any mirror drifts. Contract compatibility is exact string equality because the EA compares the string exactly.

## Release manifest

`python -m mgx.auto_updater generate-manifest --root . --version 1.0.0-demo.2` writes `release_manifest.json`: `schema_version`, `version`, `contract_version`, `channel`, `git_commit`, `created_at_utc`, `artifacts` (relative path -> sha256 + size), `safety_locks`. Lock flags are computed from the files, and generation refuses to write a manifest whose locks are not intact.

SHA-256 is an integrity checksum, not publisher authentication. Pin the manifest hash obtained out of band with `--expected-manifest-sha256` when the candidate source is not trusted.

## Decision codes

`UP_TO_DATE`, `BLOCKED_HASH_MISMATCH`, `BLOCKED_CONTRACT_MISMATCH`, `BLOCKED_CHANNEL_MISMATCH`, `BLOCKED_DOWNGRADE`, `BLOCKED_EXECUTION_LOCK_VIOLATION`, `DEFERRED_OPEN_POSITION`, `READY_TO_APPLY`, plus `BLOCKED_MANIFEST_INVALID` (unreadable or malformed manifest, reserved paths, EA version define differing from the manifest). First failing rule wins; unknown position state defers.

## Apply and rollback

1. Re-evaluate, then snapshot touched files to `rollback/<version>_<timestamp>/` with `rollback_manifest.json`.
2. Stage verified bytes, `os.replace` each file (atomic per file), write the installed `release_manifest.json` last.
3. Built-in integrity check plus an optional pluggable health check; any failure or exception restores the snapshot byte-for-byte and verifies it.
4. `rollback` restores the latest (or named) snapshot after re-hashing it and re-scanning it for execution locks. It defers while positions are active unless `--allow-open-positions` is given.

Exit codes: 0 ok, 2 blocked, 3 deferred, 4 applied then rolled back, 5 rollback failed.

Position state is a JSON file: `{"open_positions":0,"active_orders":0,"pending_lifecycle_records":0}`. The Python `OrderJournal` can raise the pending count via `--lifecycle-journal --account --server`. The EA's own `CMGXOrderLifecycle` CSV has no Python reader, so the operator must supply that count.

Windows helper: `mt5/scripts/update_mgx.ps1` (thin wrapper over the CLI; not executed on Windows in this change).
