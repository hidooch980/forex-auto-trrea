# MGX Broker Comparison & Execution Lab — Phase 1

**Status:** offline CSV analysis engine and deterministic tests added; no live data adapter or broker account integration.
**Purpose:** compare observed demo/test execution samples only when their market and account strata match.

## CSV contract

Required columns:
`broker_id,dataset_id,timestamp_utc,symbol,account_type,session,event_window,side,bid,ask,point_size,requested_price,fill_price,fill_status,latency_ms`

- `broker_id` is a local dossier identifier, not a broker endorsement.
- `dataset_id` identifies the user-supplied sample and should map to its provenance note.
- Timestamp must be ISO-8601 UTC.
- `side`: buy or sell. `fill_status`: filled, partial, rejected or requote.
- Fill price is required only for filled/partial rows and must be blank for rejected/requote.
- Prices, point size and latency are validated; non-finite numbers are rejected.
- Do not include account numbers, names, credentials, tokens or other personal data in CSV or GitHub.

## Metrics

Per broker and identical stratum (symbol, account type, session, event window):
- sample count, filled/partial/rejected/requote counts and rates;
- median and 95th percentile spread in points;
- signed directional adverse slippage from requested to filled price, mean/median/95th percentile in points;
- median and 95th percentile observed latency.

Adverse slippage is positive when the fill is worse than requested for the trade direction; negative values represent price improvement. This is a sample statistic and not a prediction.

## Comparison safeguards

- Only identical symbol/account/session/event-window strata are compared.
- A minimum sample threshold is enforced per broker and stratum (default 30).
- The engine does not create a composite broker ranking, recommendation or winner.
- Comparability does not remove selection bias, missing observations, demo/live differences, clock drift or provider-side sampling issues.
- Commission, swap, financing, market impact and withdrawal costs are not inferable from this CSV schema and must be assessed separately from current fee/contract evidence.
- Results must retain dataset IDs and the original source files under the user's own controlled storage; never commit private account data to GitHub.

## Tests

```bash
python -m unittest discover -s mgx/tests -v
```

All test fixtures are synthetic and test-only. They do not represent actual broker performance.

## Next gates

1. Add immutable-ledger event recording for each imported dataset and analysis run.
2. Add explicit provenance manifest (source, collection method, demo/live flag, timezone/clock source, account type, symbol map, sampling method, exclusions).
3. Add cost normalization for commissions, swaps, financing and conversion fees from reviewed contracts.
4. Add missing-data, outlier and clock-drift diagnostics.
5. Add independent review of methodology and a larger synthetic/property-based test suite.
6. Only later, consider a read-only local MT5 export workflow; never store secrets or enable order permissions.

This lab does not connect to brokers, fetch quotes, access accounts, send orders, or enable live trading.
