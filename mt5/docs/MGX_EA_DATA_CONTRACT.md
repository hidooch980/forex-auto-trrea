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
| `MGX_RiskState_<login>_<magic>_<scope-hash>.csv` | `Common/Files`; `FILE_CSV|FILE_ANSI|FILE_COMMON`; pipe `|`; one record, no header | V1 has 9 fields; V2/V3 have 10. Fields: schema tag, account login, magic, risk-scope hash, broker day `YYYYMMDD`, day-start equity, historical peak equity, daily-loss lock, optional lifetime drawdown lock, checksum. V1/V2 use the legacy integer checksum; V3 uses uppercase SHA-256. Day is derived from `TimeCurrent()` (broker-server calendar). | `mgx/mt5_risk_state_ingest.py:audit_mt5_risk_state_csv` validates V1/V2/V3 checksums and scope labels; `record_mt5_risk_state_csv` appends checksum-valid snapshots to Phase 3 as unverified audit evidence. | Read/open/size/scope/checksum failures return false and keep EA state unhealthy/locked. Write uses temp + flush + move; failures return false. |
| `MGX_RiskState_...csv.tmp`, `MGX_RiskState_...csv.reset.tmp` | `Common/Files`; same pipe/ANSI V3 row; transient temp files | Same 10 fields as risk-state V3. | None found. | Removed/replaced only by the existing state-write flow; no new cleanup behavior added. |
| `MGX_RiskState_....lock` | `Common/Files`; `FILE_BIN`, read/write lock handle | Binary lock sentinel; no CSV columns or record schema. | None. | Failure to open the lock prevents state read/write/initialization/reset. |
| `MGX_RiskState_....csv.bak.<TimeLocal>` | `Common/Files`; byte-for-byte copy of the pre-reset snapshot | Preserves the existing V2/V3 snapshot, not a new format. Backup suffix uses local terminal time. | None. | Reset refuses to continue if backup copy cannot be created and verified. |
| `MGX_Audit_<magic>_<symbol>_<timeframe>.csv` | `MQL5/Files`; `FILE_CSV|FILE_ANSI`; comma; header + append rows | Header and row: `time_server,symbol,magic,event,details`. `time_server` is `TimeToString(TimeCurrent(), TIME_DATE|TIME_SECONDS)`, i.e. broker-server wall time. | `mgx/mt5_audit_ingest.py:audit_mt5_audit_csv` validates the header and rows; `record_mt5_audit_csv` appends unverified rows to Phase 3. | If open fails, logs the error and returns. Writes are flushed and closed; return value is not checked in this function. Disabled when `InpEnableAuditLog=false`. |
| `MGX_DEAL_EVIDENCE_<login>_<magic>_<symbol>.csv` | `MQL5/Files`; `FILE_CSV|FILE_ANSI`; comma; append-only, no header | 13 fields: sequence, deal ticket, order ticket, position identifier, entry type, volume, symbol, magic, deal comment, intent ID, server epoch time, previous hash, record hash. Time is `TimeCurrent()` (server epoch seconds). Hash chain uses SHA-256. | None found. The EA reads/reconciles its own file. | Invalid/corrupt chain or failed hash/write returns false; the EA must not treat the evidence as valid. |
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
3. RiskState now has a strict V1/V2/V3 read-only validator and Phase 3 evidence importer in `mgx/mt5_risk_state_ingest.py`. It verifies the format-specific checksum and account/Magic/scope labels, but cannot authenticate the terminal, read Global Variables, or inspect the sidecar lock. The snapshot contains no capture timestamp; the import timestamp is not the time of the broker state. It cannot change any runtime risk lock. Python readers remain absent for deal evidence. The audit CSV now has a strict header/row validator and Phase 3 evidence importer in `mgx/mt5_audit_ingest.py`; because the legacy format has no row sequence or source hash chain, the importer derives row hashes only for stable local evidence identity and never treats them as source authentication. It requires an operator-supplied `source_instance_ref` scope label because the file contains no account login; this label is not authenticated. The MQL5 lifecycle CSV has a strict read-only validator and Phase 3 evidence importer in `mgx/mt5_order_lifecycle_ingest.py`. The importer validates the complete file before appending per-row `research_artifact` records; exact re-imports deduplicate, changed content for an existing identity/sequence conflicts, and all records remain `UNVERIFIED_LOCAL_EXPORT`, `NO_TRADE`, `execution_allowed=false`, `gfimac_ingestion=false`, and `mieds_eligible=false`. It is a local operator-invoked function, not an automatic EA-to-Gateway or remote upload path. `mgx/order_lifecycle.py` remains a distinct JSONL reference journal; it is not wire-compatible with the MQL5 CSV.
4. Both market-data writers use MQL5 `FILE_ANSI`, while the Python readers open CSV as `utf-8-sig`. Current quote fields are constrained to ASCII-compatible values. The closed-OHLC v2 exporter, importer, and JSON Schema now require `broker_server_id`, `terminal_instance_id`, and `offset_evidence_ref` to use the same bounded ASCII-safe token alphabet (`A-Z`, `a-z`, `0-9`, `.`, `_`, `:`, `-`; first character alphanumeric). This removes the previously documented non-ASCII `offset_evidence_ref` encoding mismatch for v2 rows. It does not authenticate operator labels or verify the underlying offset evidence.
5. The EA's local files are not automatically uploaded or sent to a service. Quote, closed-OHLC, audit, lifecycle, and RiskState imports are explicit local operator actions. The lifecycle importer preserves broker-server epoch as server time and does not infer UTC or broker reconciliation.

## Source references

- `mt5/Experts/MGX_Risk_Manager.mq5`: `RiskStateFileName`, `ReadRiskSnapshotUnlocked`, `WriteRiskSnapshotUnlocked`, `AuditEvent`, `PersistDealEvidence`.
- `mt5/Include/MGX_Order_Lifecycle.mqh`: `Open`, `AppendRecord`.
- `mt5/Experts/MGX_TITAN_FX_Collector.mq5`: `OpenOutput`, `ExistingHeaderMatches`, `CaptureSymbol`.
- `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`: `OpenOutput`, `CaptureSeries`.
- `mt5/Scripts/MGX_Initialize_Risk_State.mq5`, `mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5`: Common risk-state writes and reset backup.

No MQL5 file was modified; no runtime behavior or CSV layout was changed by this contract documentation.
