# MGX Scalable Market Halls — Phase 1

## Purpose and boundary
Defines six research halls and deterministic routing contracts. This is not a licensed exchange, broker, matching engine, live market venue, deployed queue, worker fleet or autonomous agent system. No orders are accepted or executed.

## Halls
- H01 Forex Hall: verified broker/provider FX instruments.
- H02 Digital Assets Hall: canonical token identity, chain and venue.
- H03 Equities Hall: exchange identity and corporate-action-aware data.
- H04 Indices Hall: provider methodology and index-level data.
- H05 Commodities Hall: contract month, expiry and roll methodology.
- H06 Macro & Rates Hall: release timestamps, observation periods and revisions.

Each hall declares eligible departments, required data fields and a research-job concurrency ceiling. The current ceiling is a policy placeholder, not measured capacity or a running worker limit.

## Scalable operating design
1. Canonical instrument identity routes each instrument to one deterministic shard for ordering and workload partitioning.
2. Halls are logical bounded contexts; they share provenance, data-quality, audit and risk contracts.
3. Jobs are immutable requests with job ID, hall, instrument, timeframe, as-of UTC, dataset/source IDs, quality status, requested departments and priority.
4. Routing fails closed when provenance is missing, quality is not PASS, a department is unauthorized, or a required department is unavailable.
5. Capacity pressure returns QUEUED; this implementation only reports the decision and does not enqueue work.
6. Future orchestration must use idempotency keys and dead-letter handling; retries must not duplicate durable results.
7. Independent audit and risk retain stop authority across every hall.

## Future production components
- Instrument master and venue-calendar adapters with source licensing review.
- Durable message broker with at-least-once delivery, idempotency keys, dead-letter queue and replay.
- Stateless workers partitioned by canonical instrument shard.
- Versioned dataset/object store and reproducibility manifests.
- Observability: queue age, throughput, retries, failure rate, data freshness and cost per research run.
- Autoscaling based on queue age and CPU/memory, with per-hall quotas and back-pressure.
- Circuit breakers for stale data, provider outage, schema drift and audit failure.

## Pilot service-level objectives
- No research job bypasses data-quality/provenance checks.
- Every accepted job carries dataset ID, source ID, as-of timestamp and algorithm version.
- Duplicate delivery does not duplicate durable results.
- Queue backlog and oldest-job age are observable per hall.
- A hall failure does not corrupt unrelated halls.
- Research worker identities have no live-order capability.

## Capacity planning
Do not claim capacity from static configuration. Benchmark representative datasets and strategies. Measure p50/p95/p99 latency, throughput, memory, queue age, retries and cost. Load-test each hall independently, then cross-hall contention and provider throttling. Set quotas from measured headroom, not arbitrary agent counts.

## Implementation
- `mgx/market_halls.py`: six hall definitions, immutable job envelope, fail-closed routing decision and stable FNV-1a instrument sharding.
- `mgx/tests/test_market_halls.py`: deterministic routing, capacity, provenance, quality and sharding tests.
- This phase is architecture and local deterministic logic only; no external runtime or services are connected.
