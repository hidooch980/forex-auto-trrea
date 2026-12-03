# MGX Intelligence League & Crisis Lab V1

**Status:** implementation foundation and test contracts added; not an activated autonomous service.
**Operating mode:** research-only. Live orders remain blocked and no paid provider or external runtime is configured.

## Intelligence League

The league compares versioned forecast records, not untraceable model opinions.

Every forecast must carry:
- forecast ID and canonical asset ID;
- model/version and UTC issue time;
- forecast horizon and probability;
- non-empty source references;
- eventual outcome and evaluation timestamp, recorded only after the horizon closes.

The initial scoring utility implements the binary Brier score. Lower is better. It is not a standalone measure of trading profitability and must be accompanied by sample size, calibration plots, base-rate comparison, regime breakdown and confidence intervals before model ranking. Forecasts must be stored before outcomes are known to prevent hindsight editing. Corrections create new immutable versions.

## Crisis Lab

The initial scenario catalogue defines six test families:
- central-bank policy shock;
- liquidity disappearance;
- stablecoin depeg;
- exchange outage/failure;
- correlation regime breakdown;
- market-data provider outage.

Each scenario lists required checks. This catalogue is a test specification, not a live detector or market simulation. Future scenario runners must use timestamped historical or clearly labeled synthetic fixtures, record assumptions, and never describe simulated prices or fills as real observations.

## AI Constitution / governance guard

The new governance module:
- permits research and internal reports within the research-only boundary;
- requires explicit human approval for external publication, paid subscriptions, sensitive account connections and risk-limit changes;
- blocks live orders even if a caller sets an execution flag, because the live order path is not implemented in this foundation;
- rejects unknown action types.

This module is a tested policy contract, not yet integrated into every existing application or broker pathway. Do not treat it as proof that all repository execution paths are guarded; separate integration audit remains mandatory.

## Test command

```bash
python -m unittest discover -s mgx/tests -v
```

All fixtures in this package are synthetic test metadata only. They are not real prices, assets, exchange listings, trader histories or performance results.

## Next acceptance gates

1. Persist forecasts append-only before outcomes are known.
2. Add calibration and proper-score reporting with sample-size thresholds.
3. Build deterministic scenario runners with explicit assumptions and failure injection.
4. Integrate the governance guard at every sensitive action boundary and prove bypass tests fail.
5. Connect only a user-approved, licensed data provider after terms, coverage, quotas and jurisdiction are reviewed.
6. Keep live execution disabled; no credentials or order permissions are introduced by this work.
