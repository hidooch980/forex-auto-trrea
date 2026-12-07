# Persistent Source Registry & Data Health Monitor — MGX v1

## Scope and status

This phase adds an offline persistence primitive for source metadata revisions and caller-reported health observations. It does **not** connect to a provider, perform a network health check, poll continuously, schedule a worker, establish licensing rights, or claim a feed is live.

Capability status:
- Source metadata: **implemented locally** with versioned, compare-and-swap revisions.
- Revision history: **implemented locally** as append-only hash-chained SQLite events.
- Health observations: **implemented as caller-submitted evidence**, not autonomous monitoring.
- Freshness state: **implemented deterministically** from observation time and an explicit threshold (default: three times the source's declared cadence).
- Provider connectivity, live collection, alert delivery, external checkpointing, protected backup, and production deployment: **not implemented**.

## Data and invariants

### Source revisions

Each source revision stores source ID, provider name and type, official HTTPS URL and terms reference, data categories and coverage, cost class, rate-limit reference, declared cadence, auth-method description (never a credential), review status and review timestamp.

Revision writes require expected_revision. The current revision comparison and append happen inside one SQLite BEGIN IMMEDIATE transaction. This prevents two concurrent writers from both committing the same next revision. Revision 1 is the initial registration. Revision history is never overwritten and is exposed through a read-only history API.

CONNECTED is rejected by this offline registry because no provider adapter exists to substantiate that status. The registry does not upgrade a source to REVIEWED or CONNECTED automatically.

### Health observations

A caller may append a SUCCESS or FAILURE observation with source ID, observed UTC time and journal-recorded UTC time, measured latency for success, short error code for failure, event ID, actor reference and idempotency key.

The API does not accept response bodies, headers, tokens, passwords, API keys, or arbitrary diagnostic blobs. Authentication method is a restricted label; failure codes are restricted to short machine-readable identifiers. actor_ref is attribution only, not authenticated identity.

Health states:
- DISABLED: source has been explicitly disabled; it never reports healthy.
- NO_OBSERVATION: no observation exists for an enabled source.
- RECENT_SUCCESS_REPORTED: latest observation is a recent caller-reported success.
- FAILURE_REPORTED: latest observation is a recent caller-reported failure.
- OBSERVATION_STALE: latest observation exceeds the threshold.
- INVALID_FUTURE_OBSERVATION: latest observation is later than the requested as-of time.

The state names intentionally say “reported”; they are not proof of provider availability. The complete observation history is exposed read-only. Failure counts and observation counts are descriptive only. No observation is synthesized when a source has no caller.

### Persistence and integrity

The SQLite store uses WAL mode, synchronous=FULL on every connection, atomic transactions, unique event IDs and idempotency keys, append-only triggers, canonical finite JSON, and a SHA-256 event chain. verify() detects ordinary chain/payload tampering and sequence gaps.

A privileged filesystem/database owner can still replace the database and recompute its chain. Production-grade tamper resistance therefore still requires independently protected backups and externally anchored checkpoints. This phase does not provide either.

## Use boundary

- Keep credentials in an approved secret manager only if one is later explicitly authorized; never put credentials in this registry, Git, event payloads, logs, or CI artifacts.
- Do not use CI as a continuous market-data runtime.
- Do not mark a provider connected based on a configuration entry or a successful unit test.
- Do not feed a caller-reported health state into a trade permission without independent source, freshness, licensing, and risk gates.
- Live orders remain disabled. This module has no order API or account permission API.

## Required future work before production claims

1. Explicit approval and selection of each data provider, rights, cost, rate limits, geography and retention policy.
2. An authorized runtime for scheduled collection and authenticated provider checks.
3. Secret management and rotation, network controls, provider-specific parsers and schema validation.
4. Independently anchored journal checkpoints, protected backups, restore drills and recovery objectives.
5. Authenticated operator identity, signed scoped approvals, independent security veto and alert delivery.
6. Integration tests against provider sandboxes or approved fixtures, failure injection, clock-skew tests and operational monitoring.
7. End-to-end MIEDS/GFIMAC freshness enforcement and historical replay without lookahead.

Until those items are separately implemented and verified, the capability remains local/offline and non-production.


## GFIMAC integration

`PersistentSourceRegistry.to_gfimac_registry()` returns the latest verified source contracts through the existing GFIMAC registry. `health_status_map(as_of_utc=...)` returns caller-reported point-in-time states for evidence fusion. A caller must explicitly set `require_source_health=True` in GFIMAC fusion to require a recent success observation; missing, stale, failed, disabled, unreviewed or future observations cannot pass that gate. The default remains backward-compatible, so production call sites still need explicit enforcement.


## MIEDS integration boundary

The persistent registry exposes a deterministic point-in-time `health_status_map(as_of_utc=...)` snapshot. MIEDS accepts this as `source_health_state_by_id`. When the caller supplies the map, every source ID referenced by an opportunity's supporting or contradictory evidence must be present and have `RECENT_SUCCESS_REPORTED`; otherwise the opportunity remains WAIT. An empty evidence-source set, missing source state, stale observation, failure, disabled source, future observation, or unreviewed source cannot be promoted. Risk and Prop vetoes retain precedence over this additional wait gate.

The MIEDS parameter remains optional for backward compatibility. A production caller must explicitly supply the snapshot; omission does not mean sources are healthy. The snapshot is caller-generated from the local registry, not a live network monitor.


## Verified offline backup and restore

The source-health SQLite journal now has a dedicated backup module, separate from the Phase 3 journal backup:
- `create_verified_source_health_backup(registry, destination)` uses SQLite's online backup API to create a consistent snapshot while the source database is in WAL mode.
- `verify_source_health_backup(path)` checks SQLite integrity, both append-only triggers, event sequence, request hashes and the complete SHA-256 chain.
- `restore_verified_source_health_backup(backup_path, destination)` restores only to a new destination. Existing files are never overwritten.
- Publication uses a same-directory temporary file and atomic hard-link creation, so a concurrent destination creator cannot be silently overwritten.
- Backup and restore return the event count and chain head hash for operator comparison.

This does **not** yet create a single coordinated backup set with the Phase 3 journal, nor an off-device/off-repository protected copy, scheduled backup, retention policy, restore drill automation or external checkpoint anchoring. Operators must back up both journals separately and keep copies outside the same device/filesystem. The source-health chain remains tamper-evident, not cryptographically immutable against a privileged owner who can replace both the database and all local copies.


## Unified local journal mode

For deployments that need one local backup unit, use `MGXIntegratedStore(path)`. It initializes the existing Phase 3 event journal (`mgx_events`) and the persistent source-health journal (`source_events`) in the **same SQLite file** while preserving their independent append-only hash chains and APIs:
- `store.phase3` is the Phase 3 `Phase3Journal`.
- `store.sources` is the `PersistentSourceRegistry`.
- `store.gfimac_snapshot(as_of_utc=...)` returns the source-contract registry and health-state map from one verified SQLite read snapshot, preventing mixed-version source/health reads.
- `store.fuse_evidence(records, as_of_utc=..., policies=...)` invokes GFIMAC fusion with that snapshot; caller-supplied source registries, health maps or health-gate bypasses are rejected.
- `store.scan_opportunities(opportunities, now_utc=..., trigger_confirmations=...)` invokes MIEDS with the store-generated health map; caller-supplied health maps or bypasses are rejected.
- `store.verify()` verifies both chains.
- `create_verified_integrated_backup(store, destination)` creates one SQLite online-backup snapshot.
- `verify_integrated_backup(path)` checks SQLite integrity, both journal tables, all four append-only triggers and both hash chains.
- `restore_verified_integrated_backup(backup, new_path)` restores both journals together and refuses overwrite.

The two journals remain logically separate and each append is its own transaction; this does not create a cross-domain transaction between a Phase 3 event and a source-registry event. GFIMAC `fuse_evidence` also requires a health snapshot by default and rejects source records without a `RECENT_SUCCESS_REPORTED` state. The only bypass is an explicit `require_source_health=False` opt-out intended for legacy fixtures, not production. Existing callers that instantiate the two stores with different file paths remain separate and must use separate backups. The unified mode is an explicit integration path, not proof that every current application caller has migrated to it.

The unified local file still needs a protected copy outside the device/filesystem, retention controls, scheduled backup operations, restore drills and independently anchored checkpoints. GitHub source control is not a suitable repository for live market records, credentials or runtime database backups.


## Fail-closed decision gates

GFIMAC `assess_record` and `fuse_evidence` now require a source-health state by default. Missing state is UNVERIFIED; stale state is STALE; disabled or future-dated observations are INVALID. MIEDS `scan_opportunities` likewise requires a complete point-in-time health map by default and keeps candidates in WAIT when it is absent or incomplete. The legacy bypass is explicit and opt-in only. This is code-level enforcement in these functions; the repository still needs a production caller/orchestrator that always constructs and passes the map from the unified local store.

The source registry's `gfimac_snapshot(as_of_utc=...)` reads and verifies the event chain once, then builds both the current source contracts and point-in-time health states from the same SQLite snapshot. This is the preferred input to GFIMAC fusion and MIEDS scanning; do not fetch contracts and health maps in separate calls when consistency matters.

Source-health observations are bound to the exact source-contract revision current when the observation is recorded. Revising a source invalidates the eligibility of prior observations for the new revision until a fresh observation is recorded. Delayed older observations cannot mask a later recorded failure; event sequence, not the observation timestamp alone, determines the latest reported state.


## Local control-center API adapter (offline/operator-reported only)

The control center now composes Phase 3 and source-health persistence through one `MGXIntegratedStore` at `MGX_JOURNAL_PATH` (or the existing default local path). The legacy `MGX_JOURNAL` reference remains an alias to `MGX_STORE.phase3` so existing Phase 3 endpoints keep their behavior.

Authenticated API surface:
- `GET /api/mgx/integrity`: verifies both append-only chains and reports event counts.
- `GET /api/mgx/sources`: lists versioned source contracts; always reports zero connected providers.
- `GET /api/mgx/source-health?as_of_utc=...`: returns a point-in-time registry/health view.
- `GET /api/mgx/sources/{source_id}/history`: reads source revision history.
- `POST /api/mgx/sources`: admin-only source registration/revision with compare-and-swap and idempotency.
- `POST /api/mgx/sources/{source_id}/observations`: admin-only caller-reported success/failure observations.

The API rejects a `CONNECTED` source status because no provider adapter exists. A manually recorded SUCCESS is explicitly reported as caller-supplied evidence; it is not an HTTP probe, feed connection, or proof of market-data freshness. Credentials are not accepted or stored. The API does not expose a BUY/SELL endpoint and every response keeps `execution_allowed=false` where applicable. These routes provide a guarded local management interface, not a live provider runtime.


## Read-only provider batch ingestion in the integrated store

The provider-neutral contracts are implemented in `mgx/provider_adapter.py`:
- `ProviderRequest` pins symbol, asset class, category, market scope, as-of time and maximum age.
- `ProviderBatch` binds normalized GFIMAC records to a source ID/revision, adapter/version, source version, rights basis and receive time.
- `validate_provider_batch` requires a reviewed source, exact source revision, exact request identity, explicit market scope and rights basis, valid timestamps, accepted record quality, and a complete batch. Partial or rejected batches are never promoted to the research journal.

The canonical `MGXIntegratedStore.ingest_provider_batch(...)` writes accepted batches as `market_data_batch` events in the existing Phase 3 journal in the same SQLite file as source metadata and health. It does not create a second `MGXLocalStore`, does not create a health observation, and does not mark the provider connected. The operator-reported health observation remains a separate explicit action.

`load_provider_records(as_of_utc=...)` replays only batches recorded by the requested cutoff and only when their source revision was already known at that same cutoff. This prevents a later source revision or later-arriving batch from leaking into historical replay. `fuse_persisted_gfimac_evidence(...)` sends those records through the existing strict GFIMAC source-contract, freshness, quality and health gates.

The batch validator is a contract, not a network adapter. No HTTP client, credentials, polling loop, scheduler, automatic observation, live feed or broker connection is implemented. Provider-specific adapters must be separately reviewed and explicitly authorized before any external data retrieval is enabled.
