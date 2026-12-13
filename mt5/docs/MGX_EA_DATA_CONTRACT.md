# MGX ↔ MT5 EA file data contract

**Contract catalogue version:** 1.0  
**Source baseline:** current PR #200 head `d1fa42f304f251f3043988bef0e57ed33e7233ea` (the earlier `82d1f23739cc6792a371cee9472df562ff15eaf5` is an ancestor)  
**Scope:** observed `FileOpen`, `FileWrite`, `FileReadString`, `FileMove`, and `FileCopy` calls in the MQL5 sources. No MQL5 source was changed to invent or normalize a format.

## Important versioning boundary

The schemas in `mgx/contracts/` carry the catalogue metadata `x-mgx-contract-version = 1.0` and an optional `contract_version` property. The current EA records do **not** serialize a `contract_version` column. No `MGX_CONTRACT_VERSION` MQL5 constant was added, because adding it to the emitted rows would change their column layout and behavior. The version therefore identifies this external description, not a version field proven to exist in existing files.

All `FILE_CSV` records are emitted using MQL5 `FILE_ANSI`. The table distinguishes terminal-local `MQL5/Files` from the shared `Common/Files` directory. MQL5 CSV writes are delimited by the separator passed to `FileOpen`; each `FileWrite` argument becomes one field.

## Files written by EA, collector, exporter and scripts

| File / pattern | Directory and format | Fields / time basis | Python reader | Error behavior |
|---|---|---|---|---|
| `MGX_RiskState_<login>_<magic>_<scope-hash>.csv` | `Common/Files`; `FILE_CSV|FILE_ANSI|FILE_COMMON`; pipe `|`; one record, no header | V1 has 9 fields; V2/V3 have 10. Fields: schema tag, account login, magic, risk-scope hash, broker day `YYYYMMDD`, day-start equity, historical peak equity, daily-loss lock, optional lifetime drawdown lock, checksum. V1/V2 use the legacy integer checksum; V3 uses uppercase SHA-256. Day is derived from `TimeCurrent()` (broker-server calendar). | `mgx/mt5_risk_state_ingest.py:audit_mt5_risk_state_csv` validates V1/V2/V3 checksums and scope labels; `audit_mt5_risk_state_backup` additionally validates a reset backup filename scope, local-time suffix, V2/V3 format and pre-reset drawdown-lock bit. It does not infer freshness or authenticate the local-time suffix. `record_mt5_risk_state_csv` appends checksum-valid snapshots to Phase 3 as unverified audit evidence; `record_mt5_risk_state_backup` records a validated backup as a distinct Phase 3 artifact, keyed by source scope and local filename timestamp. Exact retries deduplicate, while changed content at the same filename identity conflicts. Neither importer changes a live lock or enables trading. | Read/open/size/scope/checksum failures return false and keep EA state unhealthy/locked. Write uses temp + flush + move; failures return false. |
| `MGX_RiskState_...csv.tmp`, `MGX_RiskState_...csv.reset.tmp` | `Common/Files`; same pipe/ANSI V3 row; transient temp files | Same 10 fields as risk-state V3. | None found. | Removed/replaced only by the existing state-write flow; no new cleanup behavior added. |
| `MGX_RiskState_....lock` | `Common/Files`; `FILE_BIN`, read/write lock handle | Binary lock sentinel; no CSV columns or record schema. | None. | Failure to open the lock prevents state read/write/initialization/reset. |
| `MGX_TesterRiskState_<login>_<magic>_<scope-hash>.csv`, `.csv.tmp`, `.lock` | `Common/Files`; same V3 row/lock format as `MGX_RiskState_*`; written **only** inside a single MT5 Strategy Tester run when `InpTesterAutoInitRiskState=true` (default `false`); never read or written by real/demo charts | Same 10 fields as risk-state V3 (seeded from the tester deposit, both latches 0). | None (the Python importer only accepts `MGX_RiskState_*`). | Outside the tester (or in an optimization) the option is refused and audited as `TESTER_RISK_STATE_AUTOINIT_REJECTED`; failures audit `TESTER_RISK_STATE_AUTOINIT_FAILED`; the EA stays fail-closed. Replaced at the start of every tester run. |
| `MGX_RiskState_....csv.bak.<TimeLocal>` | `Common/Files`; byte-for-byte copy of the pre-reset snapshot | Preserves the existing V2/V3 snapshot, not a new format. Backup suffix uses local terminal time. | None. | Reset refuses to continue if backup copy cannot be created and verified byte-for-byte against the source before replacement. Same-second backup name collision is expected to fail closed; this has not been tested in a live MT5 terminal. |
| `MGX_Audit_<magic>_<symbol>_<timeframe>.csv` | `MQL5/Files`; `FILE_CSV|FILE_ANSI`; comma; header + append rows | Header and row: `time_server,symbol,magic,event,details`. `time_server` is `TimeToString(TimeCurrent(), TIME_DATE|TIME_SECONDS)`, i.e. broker-server wall time. | `mgx/mt5_audit_ingest.py:audit_mt5_audit_csv` validates the header and rows; `record_mt5_audit_csv` appends unverified rows to Phase 3. | If open fails, logs the error and returns. Writes are flushed and closed; return value is not checked in this function. Disabled when `InpEnableAuditLog=false`. |
| `MGX_DEAL_EVIDENCE_<login>_<magic>_<symbol>.csv` | `MQL5/Files`; `FILE_CSV|FILE_ANSI`; comma; append-only, no header | 13 fields: sequence, deal ticket, order ticket, position identifier, entry type, volume, symbol, magic, deal comment, intent ID, server epoch time, previous hash, record hash. Time is `TimeCurrent()` (server epoch seconds). Hash chain uses SHA-256. | `mgx/mt5_deal_evidence_ingest.py:audit_mt5_deal_evidence_csv` validates the full chain; it defaults to ASCII and requires an explicit operator-selected code page for non-ASCII `deal_comment` bytes because the EA writes `FILE_ANSI`. `record_mt5_deal_evidence_csv` appends audit-only Phase 3 rows. `mgx/mt5_deal_lifecycle_reconcile.py:audit_mt5_deal_lifecycle_pair` cross-checks deal/order/intent pairs against the Lifecycle CSV; its report can also be stored as audit-only Phase 3 evidence. | Invalid/corrupt chain or failed hash/write returns false; the EA must not treat the evidence as valid. |
| `MGX_ORDER_LIFECYCLE_<login>_<magic>_<symbol>_<timeframe>.csv` | `MQL5/Files`; `FILE_CSV|FILE_ANSI`; comma; append-only, no header | 20 fields: sequence, intent ID, event, account login, server, symbol, timeframe, signal-bar server epoch, magic, requested volume, filled volume, SL, TP, order ticket, deal ticket, retcode, correlation, server epoch time, previous hash, record hash. Time values are broker-server epoch seconds. | `mgx/mt5_order_lifecycle_ingest.py:audit_mt5_order_lifecycle_csv` validates the CSV; `record_mt5_order_lifecycle_csv` appends validated rows to Phase 3 as audit-only evidence. | File-open, checksum, state-transition or write failures make the lifecycle unhealthy/locked. |
| `MGX/market_data/quotes.csv` | `MQL5/Files/MGX/market_data`; `FILE_CSV|FILE_ANSI|FILE_SHARE_READ`; comma; header + append rows | 18 fields in header order: `schema_version,source,symbol,calc_mode,source_time_msc,server_utc_offset_seconds,received_utc,bid,ask,last,volume,volume_real,flags,digits,point,tick_size,quality,capture_mode`. `source_time_msc` is `MqlTick.time_msc` in broker-server epoch milliseconds. `received_utc` is ISO-8601 UTC from `TimeGMT()`; per-row offset is server minus UTC seconds. | `mgx/import_mt5_quotes.py` → `mgx/market_data_ingest.py:ingest_mt5_csv`. | Open/header mismatch refuses to append. Row write failure sets `g_write_failed` and pauses capture. Python rejects malformed, stale/future, crossed or non-FX rows; no order path. |
| `MGX/market_data/closed_ohlc_v2.csv` | `MQL5/Files/MGX/market_data`; `FILE_CSV|FILE_ANSI|FILE_SHARE_READ`; comma; header + append rows | 20 fields in header order: `schema_version,source,broker_server_id,terminal_instance_id,symbol,timeframe,bar_open_utc,server_utc_offset_seconds,offset_evidence_ref,offset_verified_at_utc,offset_valid_from_utc,offset_valid_until_utc,open,high,low,close,tick_volume,volume_kind,bar_closed,captured_at_utc`. Bar and capture timestamps are UTC ISO-8601 strings; offset is server minus UTC seconds; `bar_closed=true`, `volume_kind=BROKER_TICK`. | `mgx/mt5_ohlc_ingest.py:load_closed_ohlc_csv` and its report/provider-batch adapters. | Open/header mismatch refuses append. Write failure pauses exporter. Python quarantines v1, malformed rows, invalid offset evidence and conflicting duplicate bars. |

## Field type and schema mapping

The JSON Schemas define the raw CSV representation: every CSV field is a string before Python parsing. Numeric, timestamp, enum and hash constraints are expressed with per-field patterns and descriptions. The exact column order is recorded as `x-mgx-column-order`.

- `risk_state_v3.schema.json`: 10 pipe-delimited fields. EA can read legacy V1 (9 fields) and V2/V3 (10 fields); current EA and both scripts write V3.
- `audit_event.schema.json`: 5 comma-delimited fields.
- `deal_evidence.schema.json`: 13 comma-delimited fields.
- `order_lifecycle.schema.json`: 20 comma-delimited fields.
- `quotes_v2.schema.json`: 18 emitted fields. The Python importer also accepts an optional legacy `broker_server` column; the current collector does not emit it.
- `closed_ohlc_v2.schema.json`: 20 comma-delimited fields.

## Confirmed integration gaps and possible mismatch

1. The quote path is connected: the collector's 18-column header and row are accepted by `mgx/market_data_ingest.py`; the importer also permits a legacy optional `broker_server` column. The command-line entrypoint is manual and local.
2. The closed-OHLC path is connected through `mgx/mt5_ohlc_ingest.py`.
3. RiskState now has a strict V1/V2/V3 read-only validator and Phase 3 evidence importer in `mgx/mt5_risk_state_ingest.py`. It verifies the format-specific checksum and account/Magic/scope labels, but cannot authenticate the terminal, read Global Variables, or inspect the sidecar lock. The snapshot contains no capture timestamp; the import timestamp is not the time of the broker state. The Phase 3 importer requires operator-supplied expected account/Magic/scope values and a source-instance label; none is cryptographic attestation. It cannot change any runtime risk lock. Deal evidence now has a strict 13-field SHA-256 chain validator and Phase 3 evidence importer in `mgx/mt5_deal_evidence_ingest.py`; account login and source instance are supplied by the operator because the row data does not authenticate them. Entry type `INOUT` is retained as ambiguous reversal evidence, not treated as an opening fill. Broker-server epoch is not converted to UTC and a deal row does not prove a position is closed. `mgx/mt5_deal_lifecycle_reconcile.py` compares deal/order/intent ticket pairs across the two local exports and can persist a cross-audit report; a consistent result is local file consistency only, not broker reconciliation or proof of position closure. The audit CSV has a strict header/row validator and Phase 3 evidence importer in `mgx/mt5_audit_ingest.py`; because the legacy format has no row sequence or source hash chain, the importer derives row hashes only for stable local evidence identity and never treats them as source authentication. It requires an operator-supplied `source_instance_ref` scope label because the file contains no account login; this label is not authenticated. The MQL5 lifecycle CSV has a strict read-only validator and Phase 3 evidence importer in `mgx/mt5_order_lifecycle_ingest.py`. The importer validates the complete file before appending per-row `research_artifact` records; exact re-imports deduplicate, changed content for an existing identity/sequence conflicts, and all records remain `UNVERIFIED_LOCAL_EXPORT`, `NO_TRADE`, `execution_allowed=false`, `gfimac_ingestion=false`, and `mieds_eligible=false`. It is a local operator-invoked function, not an automatic EA-to-Gateway or remote upload path. `mgx/order_lifecycle.py` remains a distinct JSONL reference journal; it is not wire-compatible with the MQL5 CSV.
4. Both market-data writers use MQL5 `FILE_ANSI`, while the Python readers open CSV as `utf-8-sig`. Current quote fields are constrained to ASCII-compatible values. The closed-OHLC v2 exporter, importer, and JSON Schema now require `broker_server_id`, `terminal_instance_id`, and `offset_evidence_ref` to use the same bounded ASCII-safe token alphabet (`A-Z`, `a-z`, `0-9`, `.`, `_`, `:`, `-`; first character alphanumeric). This removes the previously documented non-ASCII `offset_evidence_ref` encoding mismatch for v2 rows. It does not authenticate operator labels or verify the underlying offset evidence.
5. The EA's local files are not automatically uploaded or sent to a service. Quote, closed-OHLC, audit, lifecycle, deal-evidence, and RiskState imports are explicit local operator actions. The lifecycle importer preserves broker-server epoch as server time and does not infer UTC or broker reconciliation.

## Source references

- `mt5/Experts/MGX_Risk_Manager.mq5`: `RiskStateFileName`, `ReadRiskSnapshotUnlocked`, `WriteRiskSnapshotUnlocked`, `AuditEvent`, `PersistDealEvidence`.
- `mt5/Include/MGX_Order_Lifecycle.mqh`: `Open`, `AppendRecord`.
- `mt5/Experts/MGX_TITAN_FX_Collector.mq5`: `OpenOutput`, `ExistingHeaderMatches`, `CaptureSymbol`.
- `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`: `OpenOutput`, `CaptureSeries`.
- `mt5/Scripts/MGX_Initialize_Risk_State.mq5`, `mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5`: Common risk-state writes and reset backup.

No MQL5 file was modified; no runtime behavior or CSV layout was changed by this contract documentation.


Snapshot attestation verifier boundary: `verify_mt5_snapshot_attestation` is integrated as an optional programmatic input to `ingest_mt5_account_snapshots`. It validates HMAC, snapshot digest, device/epoch/account binding and time freshness. A durable Phase 3 `security_event` consumes each nonce before the snapshot append; exact retries deduplicate, while reuse conflicts. A MAC proves possession of a provisioned shared key only: it does not prove hardware identity, authorize trading, or change the snapshot's `UNVERIFIED` trust status and `MGX_CORE_ONLY` execution authority. The local CLI does not yet provision or load trust keys.


### Integrated snapshot attestation and nonce consumption
The offline Python ingestion API can optionally receive a snapshot-ID keyed attestation map, a local key resolver, and expected device/identity-epoch values. For each supplied snapshot it verifies the HMAC, digest, identity binding and freshness before appending a deterministic security_event that consumes the nonce in the same append-only Phase 3 journal. The nonce idempotency scope is a bounded SHA-256 digest of device, identity epoch and nonce; exact retries deduplicate, while reuse for a different attestation conflicts. The nonce event is appended before the account snapshot: interruption after nonce consumption intentionally burns that nonce and fails closed. The account snapshot records verification metadata but remains UNVERIFIED, MGX_CORE_ONLY, and non-executable. This is a local programmatic import boundary, not a live transport or an authenticated MT5 terminal channel; the current CLI does not yet provision or load trust keys.


### Atomic per-account snapshot sequence enforcement
The Phase 3 journal append API now supports a scoped monotonic guard for account-twin snapshots. It checks the current maximum sequence for the account-fingerprint/terminal-instance subject inside the same SQLite `BEGIN IMMEDIATE` transaction that appends the event. Exact idempotent retries return the original event; a different payload at an already-used or older sequence is rejected. This closes the race where two local importers could both read the same old head and append out of order. It does not authenticate the source or turn a checksum/MAC into broker truth.


### Deal-evidence ANSI decoding boundary
The MQL5 deal-evidence file is written with `FILE_ANSI`, while the EA's record hash is computed over UTF-8 bytes. The importer now defaults to ASCII so ordinary ASCII records are safe across Windows ANSI code pages. If `deal_comment` contains non-ASCII characters, the operator must explicitly select the terminal's actual ANSI code page (for example `cp1252` only when that is genuinely the terminal code page). The importer then decodes using that selected code page and re-encodes canonical hash material as UTF-8. No code page is guessed.


### Account Snapshot producer gap (source-tree audit)
The repository contains `mgx/contracts/mt5_account_snapshot_v1.schema.json`, the offline JSONL validator/importer, and the optional HMAC verifier. A scan of the current `mt5/` MQL5 `.mq5`/`.mqh` sources found no writer for the `MT5_ACCOUNT_SNAPSHOT` JSONL contract or its attestation envelope. The Risk Manager has internal account/position snapshot logic for its own RiskState and audit events, but that is not the same wire contract and does not produce the JSONL file consumed by `ingest_mt5_account_snapshots`. Therefore an authenticated terminal-to-MGX snapshot export path remains NOT IMPLEMENTED; current imports require a separately supplied file and provisioned key resolver. No EA source was changed in this audit.


### Local CLI trust-key provisioning boundary
### Account Snapshot producer implementation gate

The EA-side writer remains intentionally deferred. The V1 schema requires an opaque **keyed** account fingerprint, while the EA has no approved secret-provisioning or protected-key API. A plain SHA-256 of login/server/currency would not satisfy that contract and would create a misleading identity claim. The EA also cannot currently prove a hardware-backed device identity, provision/rotate a device key, or deliver an attestation through an authenticated local transport. Embedding an HMAC key in MQL5 source, inputs, Common Files, or a repository artifact is prohibited.

A future read-only producer may proceed only after all of these are independently implemented and tested: (1) a locally provisioned per-device secret protected outside the EA source and ordinary files; (2) documented key rotation/revocation and identity-epoch handling; (3) a keyed account-fingerprint derivation shared by producer and importer; (4) collision-resistant snapshot IDs, monotonic durable sequence and nonce generation; (5) exact V1 JSON serialization with duplicate-free canonical bytes and safe file-write/flush behavior; (6) an authenticated local handoff to the importer; and (7) MetaEditor compilation plus terminal tests covering empty/large position sets, restarts, account changes, time skew, tampering and interrupted writes. Until then, only operator-supplied snapshots are accepted, trust stays UNVERIFIED, and execution remains disabled.

The offline snapshot importer CLI now accepts an optional attestation sidecar and an operator-provisioned external JSON keyring. Attested mode requires all four options together: `--attestations-json`, `--trust-keyring-json`, `--expected-device-id`, and `--expected-identity-epoch`. The attestation sidecar is a JSON object keyed by snapshot ID. The keyring schema is version `1` with a `keys` array; each entry contains exactly `key_id`, `device_id`, `identity_epoch`, and `key_hex`. Keys must be at least 32 bytes (64 hex characters); duplicate scopes and unknown fields are rejected.

Keep the keyring outside the Git working tree and backups not approved for secret storage. On POSIX, the loader rejects group/world-readable keyrings; use file mode `0600`. On Windows, this loader cannot inspect NTFS ACLs, so the operator must restrict the file ACL to the importing user. The loader rejects symlinks, non-regular files, oversized files and malformed keyrings. It does not generate, rotate, export or print key material. Never place trust keys in repository files, CI variables, logs, screenshots or issue reports.

The CLI verifies the HMAC and consumes the nonce in Phase 3 before storing the snapshot. A valid MAC is proof only that the supplied key matched the signed envelope; it does not authenticate hardware, prove a live broker state, authorize trading, or change effective trust from `UNVERIFIED`. Missing/incomplete key configuration fails closed. The non-attested import path remains available but also remains unverified. No EA writer or live terminal transport is implied by this CLI.


### Account Twin isolation for legacy MT5 evidence
RiskState snapshots, RiskState pre-reset backups, deal-evidence rows, order-lifecycle rows and deal/lifecycle cross-audits are separate `research_artifact` records in Phase 3. They are checksum/hash-chain validated local evidence only. They are not appended as `account_twin_snapshot`, are not reconciled against an independent broker feed, and cannot set or clear account risk locks. Their timestamps retain the source-specific limitations documented above; import time is not substituted for an authenticated broker-state capture time. Automated regression tests assert that these import paths remain `research_artifact` and that their outputs retain `NO_TRADE`, `execution_allowed=false`, and `gfimac_ingestion=false` where applicable.

Only the separately defined Account Snapshot contract can append `account_twin_snapshot` events. Even that path remains `UNVERIFIED` until the terminal-side producer, transport, identity binding and independent provenance controls are implemented and verified. A checksum, local file agreement, or HMAC alone does not establish current broker truth.

## Inbound MGX -> EA command proposal (contract v1, read-only shadow)

Added on branch feature/mgx-ea-5-upgrades-unified-2026-12-13. This is the first EA **input** contract; every other contract in this document is EA output.

| Item | Value |
|---|---|
| File | MQL5/Files/MGX_EA_Command_<magic>_<symbol>.csv (terminal-local, not FILE_COMMON) |
| Writer | mgx/ea_command_contract.py: write_command_csv (atomic temp file + os.replace) |
| Reader | MGX_ReadCommandRecord() in mt5/Experts/MGX_Risk_Manager.mq5 (FILE_READ, FILE_CSV, FILE_ANSI, comma delimiter) |
| Schema | mgx/contracts/mgx_ea_command_v1.schema.json (registered in mgx/contracts/registry.json as mgx_ea_command_v1) |
| Encoding / shape | ASCII, one header row plus exactly one record, 15 columns; any other shape is ignored and audited once as MGX_COMMAND_FILE_INVALID |
| Version | contract_version must equal MGX_CONTRACT_VERSION ("1.0"); unknown versions are vetoed |
| Integrity | sha256 = uppercase hex SHA-256 of the first 14 columns joined with a pipe character (same routine as RiskStateChecksum). Unkeyed checksum: detects corruption, it is NOT authentication |
| Replay | seq must be strictly greater than the last processed seq for this chart; older or equal seq is ignored |
| Expiry | expires_at_utc (YYYY-MM-DDTHH:MM:SSZ) compared with TimeGMT(); expired records are vetoed |
| Authority | trade_signal is always NO_TRADE and execution_allowed is always false |

Column order: contract_version, record_type, seq, nonce, expires_at_utc, profile_id, symbol, side, proposed_risk_percent, regime_verdict, regime_risk_multiplier, exit_proposal, trade_signal, execution_allowed, sha256.

- profile_id: DEMO, PERSONAL_REAL, PROP_CHALLENGE or PROP_FUNDED. Only DEMO can ever produce WOULD_ACCEPT; the other three are always vetoed with profile_blocked.
- regime_verdict / regime_risk_multiplier: output of mgx.market_regime.evaluate_regime_gate (ALLOW 1.0, REDUCE 0.5, BLOCK 0.0). BLOCK forces proposed_risk_percent=0. The economic-event gate and data-quality report are mandatory inputs to that gate.
- exit_proposal: NONE or ticket=<id>;new_sl=<price>;close_fraction=<0..1>;reasons=<a+b>, built from mgx.smart_exit manage_open_trade (break_even, atr_trailing, partial_close_1r).

EA behaviour (MGX_ProcessCommandShadow, called from OnTick before the execution-lock early return):

1. MGX_VETO_CHECK re-runs the local vetoes: contract/checksum, seq, expiry, symbol, profile, regime BLOCK, side permission, proposed risk versus the local cap (MGX_EffectiveRiskPercent: profile table, daily-DD throttle, spread throttle), state health, dailyLock, equityDrawdownLock, SpreadAllowed, per-symbol and total position caps, AggregateOpenRiskAllowed and FreeMarginAllowed (probed at broker minimum volume because command v1 carries no stop distance).
2. The result is written to the existing audit CSV as MGX_COMMAND_WOULD_ACCEPT or MGX_COMMAND_WOULD_VETO with seq, profile, side, risk, regime, reasons and execution=LOCKED.
3. A non-NONE exit_proposal is resolved against an EA-owned position (same symbol and magic) and checked by MGX_ExitProposalCheck (tighten-only SL, SL side, SYMBOL_TRADE_STOPS_LEVEL, SYMBOL_TRADE_FREEZE_LEVEL, volume step/minimum for partial close, initial-risk baseline present). It is logged as MGX_EXIT_PROPOSAL_WOULD_ACCEPT or MGX_EXIT_PROPOSAL_WOULD_VETO.
4. Nothing in this path calls PlaceEntry, ManagePositions or any CTrade method. The three execution locks remain false. The pre-existing MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED audit is kept because no authenticated command channel exists.

Python mirrors of both checks (ea_veto_check, exit_proposal_check) are parity-tested in mt5/tests/test_mgx_ea_five_upgrades.py. This is not MetaEditor or terminal evidence.
