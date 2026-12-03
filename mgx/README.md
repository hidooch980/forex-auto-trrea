# MGX implementation foundation

This package provides provider-neutral asset metadata validation, research governance contracts, forecast scoring utilities and a crisis-scenario catalogue. It is not a market-data adapter, price feed, autonomous trading service, or broker integration.

## Modules

- `registry.py`: canonical Forex/Crypto instrument metadata validation and complete eligible top-N snapshot checks.
- `governance.py`: fail-closed authorization contract for sensitive actions; live orders remain blocked.
- `intelligence.py`: binary Brier score, forecast-record validation and a crisis scenario catalogue.
- `tests/`: deterministic synthetic fixtures; no real market data.

## Asset registry contract

- Forex symbols must be discovered from an actual broker/provider instrument catalogue. Broker suffixes stay in `provider_symbol`; the normalized pair remains in `canonical_symbol`.
- Crypto identity includes canonical asset identity, network, contract address, venue and provider instrument. Ticker text alone is not an identity.
- EVM networks require a valid 20-byte hexadecimal contract address. Non-EVM networks retain network-specific address validation as a future adapter responsibility.
- Snapshot timestamps must be explicit UTC timestamps.
- Duplicate asset IDs and duplicate provider/venue/instrument tuples fail.
- Quarantined and inactive records remain visible for audit but do not count toward an eligible top-N snapshot.
- A top-N crypto snapshot is complete only when exactly N active crypto records have unique ranks 1 through N.
- Synthetic fixtures are test-only and never substitute for provider data.

## Run tests

From repository root:

```bash
python -m unittest discover -s mgx/tests -v
```

## Boundaries and next integration gates

1. Select a permitted data provider only after reviewing terms, coverage, quotas and jurisdiction.
2. Import the broker's actual symbol catalogue; do not manufacture a list of all currency pairs.
3. Preserve original payload hashes, provider event time, ingestion time, venue and source version.
4. Persist forecasts before outcomes; use append-only corrections and evaluate calibration with adequate samples.
5. Integrate governance checks at every sensitive action boundary and add bypass tests.
6. Add scenario runners using historical or clearly labeled synthetic fixtures.
7. Keep all agents research-only and all order permissions disabled.

No credentials, network calls, paid subscriptions, external services or live orders are used by this package.
