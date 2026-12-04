# MGX Immutable Intelligence Ledger — Phase 1

**Status:** local, deterministic hash-chain foundation implemented; production persistence and independent anchoring are not implemented.
**Scope:** research, forecasts, reviews and decisions only. This module does not connect to a market feed, broker, account, MT5 terminal or order route.

## Event contract

Each event records:
- monotonic sequence number within the ledger;
- unique event ID and event type;
- subject/asset ID;
- explicit UTC recording timestamp;
- JSON-safe payload (source IDs, model/version, timeframe/horizon, probability, assumptions, reviewer decision, etc.);
- previous event hash and current SHA-256 event hash.

Supported event types: forecast, forecast_correction, outcome, review and decision. Corrections are new events that reference an existing forecast/correction; original events are never overwritten through the API. A correction must preserve the subject ID.

## Integrity model and limits

- Canonical JSON serialization and SHA-256 hash chaining make edits, reordering and deletion detectable when the trusted head hash is retained independently.
- JSONL export/import validates the complete chain and rejects modified rows.
- The Python interface is append-only by design; this does not make a local file immutable. A person with write access can rewrite the entire file and recompute its hashes.
- Production-grade integrity requires a protected append-only/WORM store, authenticated actor identity, signed event envelopes, access controls, concurrency-safe writes, backup/restore drills and an independently retained/checkpointed head hash.
- Do not store credentials, account identifiers, personal data or secrets in event payloads.
- The ledger is not yet integrated with every legacy route, worker, dashboard, forecast producer or EA component.

## Tests

Run from repository root:

```bash
python -m unittest discover -s mgx/tests -v
```

The tests use deterministic local data only. They cover sequence/hash chaining, duplicate rejection, correction linkage, UTC validation, JSONL round-trip and tamper detection.

## Acceptance gates

1. Integrate event creation at forecast/review/decision boundaries.
2. Add authenticated actor and source provenance schemas.
3. Add concurrency-safe append storage and backup/restore verification.
4. Anchor signed head checkpoints outside the writable ledger.
5. Add route/worker integration and bypass tests.
6. Independent security review before treating this as production audit storage.

All market, broker and live-order integrations remain absent or disabled.