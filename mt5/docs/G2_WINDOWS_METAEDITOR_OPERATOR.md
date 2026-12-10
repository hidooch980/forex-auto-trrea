# MGX G2 — Windows MetaEditor operator procedure

This procedure prepares and records the local MetaEditor compile. GitHub CI and the PowerShell parser check are not MetaEditor compilation. Do not mark G2 passed until all acceptance conditions below are evidenced.

## 1. Obtain the exact source

Use source checkpoint `a683c90d41f787bca4da5d1d06031a72875a26a5` exactly for this G2 evidence run. This checkpoint includes the reviewed Stage A broker-mutation guard and the hedging-only risk-state initializer. Later changes on the stacked PR branch update documentation/tests only; do not substitute a different source commit without re-review.

Preferred options:

- Download the ZIP archive for the exact commit from GitHub and extract it without editing file contents; or
- Clone with line-ending conversion disabled:

```powershell
git -c core.autocrlf=false clone https://github.com/hidooch980/forex-auto-trrea.git
cd forex-auto-trrea
git checkout a683c90d41f787bca4da5d1d06031a72875a26a5
```

Line-ending conversion changes file bytes and therefore changes SHA-256 values. Do not normalize or re-save source files before recording hashes.

## 2. Run from the repository root

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\mt5\scripts\compile_local.ps1 -MetaEditorPath "C:\Program Files\MetaTrader 5\metaeditor64.exe"
```

The script's default scope is exactly four source files: `MGX_Risk_Manager.mq5`, `MGX_TITAN_FX_Collector.mq5`, `MGX_Initialize_Risk_State.mq5`, and `MGX_Reset_Drawdown_Lock.mq5`. It creates uniquely named EX5 files, complete MetaEditor logs, and BUILD_MANIFEST files under `dist`. The lifecycle include hash is recorded in the Risk Manager manifest.

If MetaEditor returns a non-zero process exit code, the script stops even if the log appears to say `0 errors`. Preserve and report both the exit code and the complete log; the owner must decide how to interpret the discrepancy. Do not edit the script to accept a non-zero exit code.

## 3. Evidence package required for G2

Submit all of the following:

1. Windows edition/version.
2. MetaEditor file and product version.
3. Exact Git commit SHA checked out.
4. All four BUILD_MANIFEST files.
5. All four complete MetaEditor compile logs.
6. Error and warning counts for each compilation.
7. SHA-256 of each resulting EX5.
8. Confirmation that the source hashes in the manifests match the source bytes at the reviewed commit.

## 4. G2 acceptance conditions

G2 passes only when all four default-scope compilations each report exactly `0 errors`; every warning is individually reviewed and dispositioned; each manifest source SHA-256 matches the corresponding file at the exact reviewed commit; and the three execution locks remain false in the compiled source. A parser pass or Linux CI pass is not a substitute.

The following locks must remain false:

- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`

The `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` restriction must remain in place. No live or demo order is authorized by G2.

## 5. Source hash verification

The older fixed SHA-256 table from commit `82d1f23739cc6792a371cee9472df562ff15eaf5` is historical and must not be used to validate the updated EA source. The Stage A EA and initializer were intentionally revised in the reviewed source checkpoint above.

For the exact checkout, record the source hashes generated in each BUILD_MANIFEST and independently verify them against the checked-out files with:

```powershell
Get-FileHash .\mt5\Experts\MGX_Risk_Manager.mq5 -Algorithm SHA256
Get-FileHash .\mt5\Experts\MGX_TITAN_FX_Collector.mq5 -Algorithm SHA256
Get-FileHash .\mt5\Scripts\MGX_Initialize_Risk_State.mq5 -Algorithm SHA256
Get-FileHash .\mt5\Scripts\MGX_Reset_Drawdown_Lock.mq5 -Algorithm SHA256
Get-FileHash .\mt5\Include\MGX_Order_Lifecycle.mqh -Algorithm SHA256
```

The hashes must match the corresponding manifest entries byte-for-byte. Do not compare the updated source against the historical six-file table above.

## 6. OHLC exporter scope decision

`MGX_OHLC_ClosedBar_Exporter.mq5` is not in the compile script's default four-file list. The owner must decide separately whether it should be included in G2. This preparation does not change the default list.

## 7. Owner decisions still pending

- Whether the OHLC ClosedBar Exporter should be compiled as part of G2.
- Whether PR #200 may be merged after G2 evidence and review; this document does not authorize merge.
- The disposition of PRs #201–#235. No changes to those PRs are part of this stage.
