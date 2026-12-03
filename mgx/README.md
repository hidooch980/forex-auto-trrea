# MGX implementation foundation

This package provides provider-neutral asset metadata validation, fail-closed research governance contracts, forecast scoring utilities and a crisis-scenario catalogue. It is not a market-data adapter, price feed, autonomous trading service, or broker integration.

## Modules

- `registry.py`: canonical Forex/Crypto instrument metadata validation and eligible top-N snapshot checks.
- `governance.py`: action-scoped approval evidence, expiry checks, trusted-verifier requirement and unconditional live-order denial.
- `intelligence.py`: binary Brier score, forecast-record validation and a crisis scenario catalogue.
- `tests/`: deterministic synthetic fixtures; no real market data.

## Governance integration contract

Sensitive actions require an approval record scoped to the exact action, with an approver ID, issue/expiry timestamps and a trusted verifier supplied by the application boundary. Missing verifier, verifier exception, invalid timestamp, expired approval, or scope mismatch denies the action.

The approval verifier must authenticate approval evidence using a trusted server-side identity/signature mechanism. A client-supplied boolean or client-created approval object is not proof of authorization. The current module is a reusable policy primitive; it is not yet integrated into every legacy route, worker, broker adapter or UI action. Do not treat it as complete system-wide enforcement.

Live order actions are always denied by this foundation, even if a caller supplies approval evidence. The live order path is not implemented here.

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

## Next integration gates

1. Integrate the governance guard at every sensitive application boundary and add route/worker/broker bypass tests.
2. Persist approvals and audit events in an authenticated, append-only store.
3. Persist forecasts before outcomes; use append-only corrections and evaluate calibration with adequate samples.
4. Add scenario runners using historical or clearly labeled synthetic fixtures.
5. Select a permitted data provider only after reviewing terms, coverage, quotas and jurisdiction.
6. Keep all agents research-only and all order permissions disabled.

No credentials, network calls, paid subscriptions, external services or live orders are used by this package.
