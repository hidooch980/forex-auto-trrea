# MGX Operational Acceptance Record (Local, Zero-Cost)

**Purpose:** capture evidence from the operator's Windows workstation before MGX can be called operationally accepted.

**Operating boundary:** local Windows + MetaTrader 5 + GitHub source/CI; monthly infrastructure cost ceiling $0. No VPS, hosting, paid feed, remote database, remote scheduler, live account, live orders, or external account-data transmission is authorized by this record.

> Do not put passwords, API keys, broker credentials, account numbers, personal data, or raw account statements in this file or in GitHub. Store sensitive evidence locally and record only sanitized filenames, timestamps, and SHA-256 digests here.

## 0. Build identity

| Field | Operator record |
|---|---|
| Repository | `hidooch980/forex-auto-trrea` |
| Source branch | `main` |
| Source commit SHA | |
| Downloaded source artifact URL / run ID | |
| Windows version/build | |
| Python version (must be 3.11) | |
| MT5 terminal build | |
| MetaEditor build/path | |
| Date/time and timezone | |
| Operator initials or local identifier | |

## 1. GitHub source and CI gate

- [ ] Source artifact downloaded from the reviewed commit, not an unreviewed branch.
- [ ] Artifact commit SHA matches the intended source commit.
- [ ] Exact-commit Python CI is successful.
- [ ] MT5 source-validation workflow result is recorded separately from Python CI.
- [ ] No unreviewed source modifications were made after download.

Evidence (run IDs, commit SHA, artifact name):
  
## 2. Local Control Center gate

- [ ] Python 3.11 virtual environment created.
- [ ] Dependencies installed from the repository lock/requirements instructions.
- [ ] First administrator bootstrapped locally using the documented secure prompt.
- [ ] Service binds only to `127.0.0.1:8000`; no LAN/internet bind or port forwarding.
- [ ] Local login, session, role, CSRF and health checks completed.
- [ ] Bootstrap environment variables cleared after first setup.
- [ ] Local SQLite backup created and restored to a separate test location successfully.

Evidence (sanitized log names, timestamps, test results, backup/restore hashes):

## 3. MetaEditor compile gate — four files required

Run from the repository root using `mt5/scripts/compile_local.ps1` and the installed MetaEditor executable.

- [ ] `mt5/Experts/MGX_Risk_Manager.mq5`
- [ ] `mt5/Experts/MGX_TITAN_FX_Collector.mq5`
- [ ] `mt5/Scripts/MGX_Initialize_Risk_State.mq5`
- [ ] `mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5`

Acceptance:
- [ ] All four compile with zero errors.
- [ ] Every warning reviewed and disposition documented; no unexplained warning accepted.
- [ ] Four expected EX5 outputs exist in the unique build directory.
- [ ] Build manifest and SHA-256 hashes retained locally.
- [ ] Existing EX5 files, source files, previous build outputs and logs were not overwritten or deleted.

| File | Compiler result | Warnings and disposition | EX5 SHA-256 | Local log filename |
|---|---|---|---|---|
| Risk Manager | | | | |
| TITAN FX Collector | | | | |
| Initialize Risk State | | | | |
| Reset Drawdown Lock | | | | |

## 4. MT5 Strategy Tester gate — demo/test environment only

- [ ] Test uses a demo/test account, never a live account.
- [ ] Exact EA source/build hash recorded.
- [ ] Symbol contract, digits, tick size/value, volume limits and account mode verified from terminal/broker evidence.
- [ ] Spread, commission, swap and realistic slippage assumptions documented.
- [ ] Rejected orders and ambiguous trade return codes tested.
- [ ] Partial fills and multiple hedged positions tested where supported.
- [ ] Per-account + Magic risk aggregation tested.
- [ ] Duplicate-entry guard and multiple-chart mutex behavior tested.
- [ ] Daily rollover, drawdown lock and persistence tested.
- [ ] Terminal restart/reconnect and unavailable deal-history behavior tested.
- [ ] Results reviewed for look-ahead, data quality and unrealistic fills.

Attach or retain the Strategy Tester report locally. Record its sanitized filename and hash:

## 5. Demo forward and local data gate

- [ ] New EA entries remain disabled at initial commissioning.
- [ ] TITAN collector confirmed read-only; no order functions or outbound upload.
- [ ] CSV schema v2 and `server_utc_offset_seconds` verified.
- [ ] Collector captures only intended Market Watch symbols; coverage limitations recorded.
- [ ] Importer accepts valid rows and rejects stale, future, crossed, malformed and unmapped rows.
- [ ] Duplicate/replay behavior verified.
- [ ] Missing, stale, conflicting or unlicensed evidence results in WAIT / NO TRADE.
- [ ] No news/COT/options/sentiment/crypto data is represented as connected or live when unavailable.
- [ ] Demo forward run completed for a predeclared observation period.

Demo observation window, symbols, sanitized report name/hash, and limitations:

## 6. Recovery, backup and security gate

- [ ] Control Center restart tested.
- [ ] MT5 terminal restart tested with new entries disabled.
- [ ] Risk-state persistence and account/server/Magic scoping checked.
- [ ] Missing/invalid initial-risk baseline remains fail-closed.
- [ ] Stale-lock recovery follows the operator-controlled runbook; no blind reset.
- [ ] Local database and terminal evidence backed up.
- [ ] Backup restored to a separate test location and integrity verified.
- [ ] Secrets scan and dependency review completed.
- [ ] Independent risk/security reviewer recorded findings and sign-off.
- [ ] Emergency stop and incident procedure tested without enabling live orders.

Reviewer and sanitized evidence references:

## 7. Release decision

Select exactly one disposition:

- [ ] **BLOCKED** — one or more required gates failed or lack evidence.
- [ ] **DEMO-VALIDATED** — local compile, Strategy Tester, demo and recovery evidence accepted; live trading remains disabled.
- [ ] **RESEARCH-ONLY ACCEPTED** — local research workflow validated; EA execution remains disabled.
- [ ] **NOT APPROVED FOR LIVE** — this template does not authorize live trading.

Outstanding blockers and owners:

Final reviewer decision/date:

## 8. Non-negotiable safety invariants

- Live execution stays disabled unless a separate, explicit approval and independent release review authorize a later change.
- This acceptance record does not authorize a broker connection, credential transfer, paid provider, hosting, or any monthly cost.
- GitHub CI success is not a MetaEditor compile, Strategy Tester result, demo validation, or production certification.
- The local-only service is unavailable when the workstation, MT5 or Control Center is stopped; it is not a 24/7 service.
- Any unknown, stale, conflicting, or failed state is BLOCKED / WAIT, never silently promoted to healthy.
