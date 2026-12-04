# MGX Read-Only Provider Adapter Contract

## Purpose

`mgx/provider_adapter.py` defines a deterministic normalization boundary for market-data adapters. It does not fetch data or call a provider. An adapter receives a payload supplied by its caller and returns a typed `ProviderBatch`.

## Required provenance

Each batch carries request ID, reviewed source ID and exact registry revision, adapter ID/version, provider source version, declared rights basis, batch receive time, completeness flag, and normalized GFIMAC `DataRecord` objects.

## Validation rules

- Source must be reviewed and the exact registry revision must match.
- Request, source, symbol, asset class, category, market scope, source version, and rights basis must agree exactly.
- Rights basis cannot be blank, unknown, or `UNVERIFIED`; this is a declared basis, not legal proof of licensing.
- Records must have valid IANA timezone and UTC timestamps, event time no later than receive time, processing no earlier than receive time, and no future processing/receive times.
- Stale records, every occurrence of duplicate record IDs, unsupported quality states, out-of-coverage symbols, and category/scope mismatches are rejected. Batch size is capped at 10,000 records.
- Partial or incomplete batches are never promotion-eligible. Only a complete batch in which every record passes returns `promotion_eligible=True`.

## Explicit limitations

- This is a contract and validator, not a connected adapter, feed, network client, scheduler, or monitor.
- No credentials or secrets are accepted or stored.
- A successful validation proves internal contract consistency only; it does not prove that the source was contacted or that the source's claims are true.
- Provider terms, costs, rights, and data provenance still require independent review.
- The output is evidence for downstream evaluation, not a trading signal or order.

## Application boundary

`MGXLocalStore.validate_provider_batch(batch, request=...)` resolves the latest persistent source revision and contract itself before validation. This prevents a caller from supplying a different in-memory source contract or stale revision to the preferred validation path. The method validates only; it does not persist the batch, mark the source live, or create a health observation.
