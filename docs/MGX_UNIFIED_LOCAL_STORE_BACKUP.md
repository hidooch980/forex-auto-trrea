# MGX Unified Local Store and Verified Backup

## Purpose

The local persistence boundary coordinates two independently hash-chained append-only ledgers in two independent SQLite database files:

- Phase 3 research and operational events (`mgx_events`)
- Source Registry revisions and caller-reported health observations (`source_events`)

Use `MGXLocalStore(path)` as the composition root. It opens the Phase 3 ledger at the supplied path and the Source Registry in a separate sibling file and exposes a combined integrity report. Existing lower-level APIs remain available for compatibility.

## Backup and recovery

- `MGXLocalStore.create_backup(destination)` refuses to run if either ledger fails integrity verification.
- Backup uses SQLite's online backup API, so both database files and their append-only triggers are captured in one verified backup bundle containing both database snapshots.
- The backup verifier checks SQLite integrity, Phase 3 chain, source registry chain, and append-only triggers for both ledgers when present.
- The report includes both event counts and both chain heads.
- Restore is non-destructive: `MGXLocalStore.restore_to_new_path(backup, destination)` refuses an existing destination and verifies both ledgers after restore.
- A Phase 3-only database remains supported; source-registry fields in its backup report are absent/zero.

## Important boundaries

- The two event chains are independently verifiable; this does not create a cross-ledger atomic transaction. A business operation that must atomically write both ledgers still needs a dedicated transaction boundary.
- A local privileged filesystem owner can replace the whole SQLite file and its chains. Production-grade tamper resistance requires an independently protected, externally anchored checkpoint and a separately protected backup destination.
- This is local/offline storage. It does not provide remote replication, a scheduler, live source polling, alert delivery, provider authentication, broker access, or always-on operation.
- Health observations remain caller-reported, not proof of network reachability.
- No live order or execution capability is added.

## Acceptance checks

- One backup contains both Phase 3 and Source Registry event histories.
- Restored database verifies both chains and reproduces source health state.
- Tampering with the source registry payload or removing its append-only trigger causes backup verification to fail.
- Existing Phase 3-only backup and restore behavior remains supported.

## GFIMAC source-health gate

The persistent registry provides `to_gfimac_registry()` and `health_status_map(as_of_utc=...)`. GFIMAC evidence fusion accepts `source_health_by_id` and `require_source_health=True`. With the gate enabled, only `RECENT_SUCCESS_REPORTED` passes; absent, unreviewed, stale, failed, disabled, future-dated, or unsupported states cannot be treated as healthy. The gate remains opt-in for legacy compatibility, so production callers must explicitly enable it. MIEDS has its separate optional `source_health_state_by_id` gate; omission remains a legacy path and is not proof of health.

The preferred application entry points are `MGXLocalStore.fuse_gfimac_evidence(...)` and `MGXLocalStore.scan_mieds_opportunities(...)`. These methods construct the current registry/health snapshot themselves and force the corresponding health gate on. Callers cannot override the gate arguments through keyword options. Legacy low-level functions remain available for compatibility and are not the preferred production path.
