# MT5 raw export evidence intake (offline)

## Purpose

Preserve the exact broker-export file before any manual normalization for the offline financial reconciliation workflow. This utility is local-only and never contacts MetaTrader, a broker, or an external service.

## Required operator metadata

The intake manifest requires:

- export format (for example, the operator-observed MT5 HTML or CSV format);
- exact account login, server name, and account currency;
- requested history period start/end as ISO-8601 timestamps with explicit timezone offsets;
- timezone used to interpret the exported history;
- export timestamp with timezone;
- operator label (a descriptive label, not an authenticated identity);
- normalization mapping version planned for any later normalized CSV.

The date interval is recorded as operator-supplied scope metadata. The tool does not prove that the broker export actually contains every deal in that interval or that filters were not applied.

## Archive and verify

From the repository root:

```bash
python -m mgx.mt5_export_evidence archive \
  --source ./incoming/mt5-deals.html \
  --evidence-root ./local-evidence \
  --metadata-json ./incoming/mt5-export-metadata.json

python -m mgx.mt5_export_evidence verify \
  --evidence-root ./local-evidence \
  --manifest mt5-raw-exports/<archive-name>.manifest.json
```

The archive is byte-for-byte, content-addressed by SHA-256, and created without overwriting an existing path. The manifest records the original filename, byte count, hash, account scope, period, timezone, export time, operator label and mapping version. Archive and manifest files are local evidence and should not be committed to Git.

## Normalization and reconciliation boundary

1. Archive and verify the original export first.
2. Keep the archived original unchanged.
3. Produce a separate normalized CSV using a documented mapping version and preserve every source row/value. Do not silently drop unsupported rows or convert missing values to zero.
4. Record the normalized CSV's own SHA-256 and the transformation procedure/operator separately before reconciliation. This intake utility intentionally does not normalize or claim a verified mapping.
5. Run `mgx.mt5_financial_reconcile` only against the separate normalized CSV and the local deal ledger. The reconciliation output should be retained alongside the raw manifest and normalization record.

## What the hashes do and do not prove

- SHA-256 verifies that the archived bytes still match the bytes hashed at intake.
- It does not authenticate the broker, prove that the export came from the claimed terminal/account, establish completeness, validate the date filters, or establish legal/tax correctness.
- The operator label and metadata are self-reported, not cryptographically signed.
- `authenticity` and `completeness` remain `NOT_VERIFIED`; no operator flag in this intake tool can promote them to verified.
- No account credentials, orders, balances, or files are transmitted. `execution_allowed` is always false.

## Tests

`python -m unittest mgx.tests.test_mt5_export_evidence -v`

Tests use synthetic local files only. They are not evidence of a real broker export or a MetaTrader terminal test.
