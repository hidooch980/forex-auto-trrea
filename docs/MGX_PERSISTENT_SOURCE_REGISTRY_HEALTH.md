# MGX Persistent Source Registry & Data Health Monitor

## Purpose
This phase adds durable, replayable source configuration and caller-supplied health observations on the existing Phase 3 local SQLite append-only journal. It does not create a second database, external provider, scheduler, daemon, dashboard, or order path.

## Capabilities
- Source registration is revision 1; `CONNECTED` is rejected until a provider adapter can substantiate it, and authentication metadata is restricted to non-secret method labels. later changes require an explicit expected current revision and append a new immutable revision.
- Every source revision is serialized into a canonical journal event. The source catalogue is rebuilt by replaying the verified journal; damaged chains fail closed.
- Deterministic, collision-resistant idempotency keys protect each source/revision slot. Concurrent writers targeting one revision have a single winner; an identical retry returns the original event, while a different payload conflicts. Identical retries return the original event; conflicting payload reuse is rejected by the journal's atomic uniqueness/idempotency transaction.
- Health observations are explicit caller-supplied SUCCESS/FAILURE events with UTC time, optional latency, and a short error code. No credentials, tokens, request headers, or response bodies are stored.
- Health state is derived at a supplied point-in-time: UNKNOWN, HEALTHY, LATE, FAILED, or DISABLED. HEALTHY means only that a caller supplied a recent successful observation; it is not proof of provider availability now.
- Freshness threshold for LATE is greater than two times the source's declared update cadence. The cadence is configuration, not an observed service-level guarantee.

## Hard boundaries
- No network fetch, API key, secret storage, licensed feed, news provider, or continuous monitoring worker.
- No source is considered CONNECTED merely because it was registered or observed.
- No automatic MIEDS/strategy promotion is performed from health state.
- Journal integrity is tamper-evident, not externally anchored immutable storage. A privileged filesystem owner can replace the database.
- actor_ref is caller attribution, not authenticated identity or approval.
- Live trading and order execution remain disabled.

## Capability state
- Persistent source catalogue: IMPLEMENTED (offline journal-backed).
- Revision history and replay: IMPLEMENTED (verified local journal).
- Health observation intake and point-in-time assessment: IMPLEMENTED (caller-supplied observations only).
- Provider connectivity / always-on health monitoring: NOT IMPLEMENTED.
- External protected backup / independent checkpoint: NOT IMPLEMENTED.
- Production security / authenticated operator identity: NOT IMPLEMENTED.
