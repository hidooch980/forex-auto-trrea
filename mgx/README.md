# MGX implementation foundation

This package is a provider-neutral foundation for asset identity and snapshot
validation. It is not a market-data adapter, price feed, trading engine, or
broker integration.

## Asset registry contract

- Forex symbols must be discovered from an actual broker/provider instrument
  catalogue. Broker suffixes stay in `provider_symbol`; the normalized pair
  remains in `canonical_symbol`.
- Crypto identity is the combination of canonical asset identity, network,
  contract address, venue, and provider instrument. Ticker text alone is not
  an identity.
- Snapshot timestamps must be explicit UTC timestamps.
- Duplicate asset IDs and duplicate provider/venue/instrument tuples fail.
- Quarantined and inactive records remain visible for audit but must not be
  treated as tradable instruments.
- A top-100 crypto snapshot is complete only when the caller explicitly
  validates 100 unique ranked records with ranks 1 through 100.
- Synthetic fixtures are test-only. They are never a substitute for provider
  data and are clearly marked `TEST_FIXTURE` / `TEST_ONLY`.

## Run tests

From repository root:

```bash
python -m unittest discover -s mgx/tests -v
```

## Next integration gates

1. Choose a permitted data provider and verify its terms, coverage, quotas and
   jurisdictional availability before implementing an adapter.
2. Import the broker's actual symbol catalogue; do not manufacture a list of
   all currency pairs.
3. Add a source adapter that preserves original payload hash, provider event
   time, ingestion time, venue and source version.
4. Add point-in-time snapshots and reconciliation before enabling council
   analysis.
5. Keep all agents research-only and all order permissions disabled.

No credentials, network calls, paid subscriptions, external services or live
orders are used by this package.
