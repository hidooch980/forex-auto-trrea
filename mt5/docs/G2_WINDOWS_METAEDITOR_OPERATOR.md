# MGX G2 — Windows MetaEditor operator procedure

This procedure prepares and records the local MetaEditor compile. GitHub CI and the PowerShell parser check are not MetaEditor compilation. Do not mark G2 passed until all acceptance conditions below are evidenced.

## 1. Obtain the exact source

Use the current repaired PR #200 head `d1fa42f304f251f3043988bef0e57ed33e7233ea` exactly for this G2 evidence run. Re-check the PR head before compiling; if it has advanced, stop and use the newly reviewed exact head instead.

Preferred options:

- Download the ZIP archive for the exact commit from GitHub and extract it without editing file contents; or
- Clone with line-ending conversion disabled:

```powershell
git -c core.autocrlf=false clone https://github.com/hidooch980/forex-auto-trrea.git
cd forex-auto-trrea
git checkout d1fa42f304f251f3043988bef0e57ed33e7233ea
```

Line-ending conversion changes file bytes and therefore changes SHA-256 values. Do not normalize or re-save source files before recording hashes.

## 2. Run from the repository root

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\mt5\scripts\compile_local.ps1 -MetaEditorPath "C:\Program Files\MetaTrader 5\metaeditor64.exe"
```

The script's default scope is exactly four source files: `MGX_Risk_Manager.mq5`, `MGX_TITAN_FX_Collector.mq5`, `MGX_Initialize_Risk_State.mq5`, and `MGX_Reset_Drawdown_Lock.mq5`. It creates uniquely named EX5 files, complete MetaEditor logs, and BUILD_MANIFEST files under `dist`. The lifecycle include hash is recorded in the Risk Manager manifest.

MetaEditor 5.0.0.6410 (observed on a Windows Server 2025 GitHub runner) returns process exit code `1` even for a clean `0 errors` compile. The script therefore accepts exit code `0` or `1` only when both of these hold: the complete MetaEditor log exists and contains an exact `Result: 0 errors, N warnings` summary, and the expected EX5 exists and is larger than 0 bytes. Any other exit code, any non-zero error count, a missing log, or a missing/empty EX5 stops the script. Each BUILD_MANIFEST records `metaeditor_exit_code`, `error_count`, and `warning_count`. Preserve and report the complete log and exit code.

Default source and output paths are resolved inside the script body (`$PSScriptRoot` is empty in `param()` defaults under `powershell -File`).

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

## 5. Source SHA-256 reference — branch feature/mgx-ea-5-upgrades-unified-2026-12-13

These hashes were recomputed after the five MGX EA upgrades (inbound command contract v1, MGX_VETO_CHECK, per-profile limits and dynamic throttles, MGX_ExitProposalCheck, strict hedging-only OnInit). Parent commit: `0186b559f5c825c08a490e2ceca867f20acbb524` (PR #245 head). `MGX_Risk_Manager.mq5` was re-hashed after the audit-only rate limit for repeated `DURABLE_RISK_STATE_RELOAD_FAILED` CSV writes (fail-closed entry blocking unchanged). They are SHA-256 of the exact LF-terminated repository bytes; compare them against the files you copy into MQL5 before compiling:

```text
98780f1b761ed1dad87d90a2776363e7f3ad2c95fac3d6ee9858e507212e35e4  mt5/Experts/MGX_Risk_Manager.mq5
48910b8acc5b594cad5df3ff2430503c8ae55d77d2ec1d0134b99ed27ee8119b  mt5/Experts/MGX_TITAN_FX_Collector.mq5
de188ffc802cc74ddc27656c1e0b7fc536f037207af45103f140fb8163b27b58  mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5
ee22eb69fdeeba69231c70bc614650901de07f88a61c651a66883080322d12d5  mt5/Include/MGX_Order_Lifecycle.mqh
a8bae2f00e5602b9565fe6350e4484099cf77552a78fda1947f218146748fbcb  mt5/Scripts/MGX_Initialize_Risk_State.mq5
80dd3fd997a1fc19e414043ede59f2076fa4763c730688f865984dc00449d452  mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5
```

This branch changed only `MGX_Risk_Manager.mq5` relative to its parent `0186b559`. Relative to the older PR #200 reference (commit `82d1f23739cc6792a371cee9472df562ff15eaf5`), `MGX_OHLC_ClosedBar_Exporter.mq5` and `MGX_Reset_Drawdown_Lock.mq5` also differ because they were changed earlier in the PR #245 stack; `MGX_Risk_Manager.mq5` was `00c69a02a84cc645597c734c0c075ae032d8ddce758b09206ad836e9a4aa3d60` there. If any hash differs on your Windows copy, stop and investigate (line-ending conversion is the usual cause) before compiling.

**Versioning update (parent `99f190ac`, origin/main after PR #248).** The only source change since the hashes above were first recorded is one added define (plus a one-line comment) in `MGX_Risk_Manager.mq5`: `#define MGX_EA_VERSION "1.0.0-demo.1"`, which must equal `MGX_VERSION` in `mgx/versioning.py`. The Risk Manager hash was `e30e8c3b95a9ace9c9d87e1c07dd1bf04719c4a52376ef0819d692ecc52b932f` before this change. The new hash is **not** compile evidence: G2 is still NOT RUN and no MetaEditor compile or MT5 test was performed for this change. The execution locks are unchanged (`MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, hedging-only `INIT_FAILED`).

## 6. OHLC exporter scope decision

`MGX_OHLC_ClosedBar_Exporter.mq5` is not in the compile script's default four-file list. The owner must decide separately whether it should be included in G2. This preparation does not change the default list.

## 7. Owner decisions still pending

- Whether the OHLC ClosedBar Exporter should be compiled as part of G2.
- Whether PR #200 may be merged after G2 evidence and review; this document does not authorize merge.
- The disposition of PRs #201–#235. No changes to those PRs are part of this stage.

**Reset script warning fix.** `MGX_Reset_Drawdown_Lock.mq5` lines 69-70 previously produced two MetaEditor `warning 43` (`ulong` to `long`). They now use explicit `(long)FileSize(...)` casts with unchanged logic; the new hash is listed above. Execution locks are unchanged. This edit alone is not compile evidence; G2 passes only with the Windows run artifacts.

**Tester-only durable risk state init (branch `feat/mt5-tester-durable-risk-state-init`).** `MGX_Risk_Manager.mq5` gained the opt-in input `InpTesterAutoInitRiskState=false`, a tester-only snapshot namespace (`MGX_TesterRiskState_*`) and `TesterAutoInitRiskState()`. The Risk Manager hash in the table above is the hash of that source (the previous hash `958624a9e22ab1fc4ec75cd8510ba04dace7c8b4cf7d4002e31411d081d60841` matches the PR #256 EX5 `DFA13756…6381`). The new hash is **not** compile evidence until the G2 workflow is run on the exact merged source. Execution locks are unchanged.

**On-chart dark dashboard (branch `feat/mt5-ea-dark-dashboard`).** `MGX_Risk_Manager.mq5` gained input group `09 - Dashboard` (`InpShowDashboard=true`, `InpDashboardCorner`), an `OnTimer` display refresh and a `MGX_DB_`-prefixed chart-object dashboard compiled into the same single EX5 (no new include file, so the compile scope and lifecycle include hash are unchanged). It is display plus guarded controls only: pause is the only action, resume/close buttons are greyed `[LOCKED]` and refused with the `DASHBOARD_ACTION_REFUSED_LOCKED` audit event, and it is fully off in a non-visual Strategy Tester and in optimization. The Risk Manager hash in the table above is the hash of that source. The new hash is **not** compile evidence until the G2 workflow is run on the exact merged source, and the dashboard has not yet been verified on a live MT5 chart. Execution locks are unchanged (`MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, hedging-only `INIT_FAILED`).

**SGB prop-rule overlay and device ID (branch `feat/mt5-sgb-prop-rules`, stacked on `feat/mt5-ea-dark-dashboard`).** `MGX_Risk_Manager.mq5` gained input groups `10 - Prop rules` (`InpPropRuleSet=MGX_PROP_NONE` default) and `11 - Device identity` (`InpExpectedDeviceId=""`), a stricter-only SGB overlay and a terminal-installation Device ID, still inside the single EX5. The Risk Manager hash in the table above is the hash of that source. The new hash is **not** compile evidence until the G2 workflow is run on the exact merged source. Execution locks are unchanged (`MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, hedging-only `INIT_FAILED`).

**Voter data + DEMO-only close (branch `feat/mt5-voters-dxy-news-democlose`, rebased on `f12f1c6b`).** `MGX_Risk_Manager.mq5` gained a synthetic DXY (ICE formula over six H1 legs, or a real DXY/USDX symbol when the broker has one), a read-only `MQL5\Files\MGX\news_calendar.csv` fallback for the news voter (no data is now NEUTRAL with a warning chip, not BLOCK), and a DEMO-only, two-step, reduce-only close path for CLOSE ALL / WIN / LOSS (`ACCOUNT_TRADE_MODE_DEMO` + DEMO profile + hedging; close by ticket only; audited `DASHBOARD_CLOSE_REQUESTED/CONFIRMED/RESULT`). RESUME stays `[LOCKED]`. The Risk Manager hash in the table above (previous `86a25a19efa68955b0c714a6bdf64347ab41b10de418ac461fde9a42cf7b02ae`) is the hash of that source and is **not** compile evidence until the G2 workflow runs on it. Execution locks are unchanged (`MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, hedging-only `INIT_FAILED`).
