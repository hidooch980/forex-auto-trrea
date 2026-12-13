# MGX MT5 Risk-State Durability and Threat Model

Date: 2026-12-07
Scope: `mt5/Experts/MGX_Risk_Manager.mq5` and `mt5/Scripts/MGX_Initialize_Risk_State.mq5`.

## Current design and verified source properties

- Risk snapshots are local files in MT5 `FILE_COMMON`, scoped by account login, Magic Number, broker server and account currency.
- Snapshot V3 stores the broker-server day, day-start equity, all-time peak, a daily-loss latch, a separate lifetime equity-drawdown circuit-breaker bit and an uppercase SHA-256 checksum over the serialized payload. The reader accepts V1/V2 legacy rolling checksums for migration. If a V1 combined lock is active at migration, it is conservatively mapped to the lifetime lock. A V1 lock already cleared by an earlier daily rollover cannot reveal a historical drawdown breach; only the current drawdown is recalculated. V3's unkeyed SHA-256 detects accidental corruption but is not keyed authentication and does not prevent deliberate rewriting by a party able to edit the file.
- The reader rejects missing/unreadable/oversized files, wrong format or scope, extra fields, checksum mismatch, invalid date/equity/peak values and invalid lock values. V1 snapshots with an active combined lock migrate conservatively with the lifetime drawdown lock active.
- Snapshot writes use a temporary file, `FileFlush`, close, then `FileMove`; a lock file is opened without share flags around read/merge/write operations.
- The initializer requires an explicit confirmation flag and an exact account/Magic-scoped approval phrase. It refuses to overwrite an existing state file. The separate drawdown-reset script requires a retail hedging account, no open positions or pending orders, an explicit approval phrase and all MGX EAs detached; it validates the V2/V3 source snapshot, creates a pre-reset backup, verifies the backup is byte-identical to the source before replacement, and changes only the V3 lifetime lock bit. The script's `InpConfirmAllEAsDetached` flag and approval phrase are operator assertions, not a programmatically verified inventory of attached terminals. Backup names use `.bak.<TimeLocal()>`; the suffix is a local-clock epoch token, not UTC or authenticated capture time. The Python read-only backup auditor validates filename scope, numeric suffix, V2/V3 checksum and the pre-reset drawdown-lock bit. It deliberately does not infer freshness, ordering, successful restoration, or account-state completeness from that suffix.
- Existing state is not silently reconstructed from unscoped legacy terminal globals. If state cannot be loaded, the EA's risk-state health gates are intended to block new entries.
- No remote endpoint or network bridge is part of this local risk-state path. Stage A execution remains compile-time locked.

## Security guarantees that must not be overstated

1. **The checksum is not cryptographic authentication.** V3 uses an unkeyed SHA-256 digest; V1/V2 use a legacy rolling checksum. These detect accidental corruption, but neither proves source authenticity or prevents a party who can edit the file from recomputing the digest.
2. **There is no trusted anti-rollback anchor.** A previous, internally valid snapshot can be restored. The local file and terminal Global Variables do not provide an independent monotonic counter or trusted hardware root.
3. **Account scoping is not authentication.** Account login, Magic Number, server and currency reduce accidental cross-scope reuse; they do not prove the broker identity or protect a compromised terminal.
4. **Atomicity and durability are not yet proven on MetaTrader.** The source uses a temp-file/flush/rename pattern and an exclusive file handle, but actual crash consistency, lock contention, terminal restart and filesystem behavior have not been tested in a live MT5 terminal on supported operating systems.
5. **The risk snapshot is not a complete position ledger.** Initial per-position R baselines are stored separately in terminal Global Variables. Their lifecycle, expiry and recovery need separate testing; do not infer that the snapshot file alone restores all position-management state.
6. **A valid local state can still be stale.** There is no broker statement reconciliation or independent trusted equity source in this offline Stage A design.

## Required fail-closed behavior

- Missing, corrupt, malformed, wrong-scope, unreadable or out-of-range state must not be treated as a fresh account.
- A missing day marker with an existing lock marker must preserve the lock until a validated rollover.
- A same-day older snapshot must not lower a known higher peak or clear a daily loss lock.
- A timestamp/day regression must not silently reset peak equity or daily loss state.
- A lifetime equity-drawdown lock is independent of the daily-loss latch and must never be cleared by broker-day rollover.
- Any lock acquisition or persistence failure must keep new-entry permission disabled.
- Manual bootstrap is a controlled state-creation operation, not a recovery shortcut. Historical peak equity must be independently checked by the operator.

## Work required before production claims

P0:
- Add a cryptographic integrity format (for accidental corruption and stronger tamper evidence) with explicit format versioning; do not call an unkeyed hash authentication.
- Design anti-rollback using a genuinely independent trusted anchor. If no such anchor is approved and available, document that malicious rollback cannot be prevented offline.
- Exercise two-chart lock contention, forced termination during write, disk-full/read-only failures, corrupt/truncated/extra-field files, restored older snapshots, broker-day rollover and terminal restart in MetaTrader 5.
- Test recovery and cleanup of per-position Global Variables separately from the account risk snapshot.
- Validate `Scripts/MGX_Reset_Drawdown_Lock.mq5` in MetaEditor and MT5 terminal tests, including concurrent charts and stale cache behavior. No automatic rollover or chart toggle may clear the lifetime lock.
- Test backup collision behavior, backup read failures, byte mismatch, truncated backup, and restoration from a validated backup using a separate operator-approved recovery procedure. A same-second filename collision must fail closed rather than overwrite an existing backup. No automatic restore is permitted.
- The Python backup audit validates one operator-selected file; it does not enumerate terminal Common Files, compare filesystem modification times, determine retention, or authenticate the source terminal.

P1:
- Verify broker-server date semantics and daylight-saving transitions against target brokers.
- Add an operator-visible diagnostic that distinguishes missing, corrupt, stale and locked states without weakening fail-closed behavior.
- Obtain independent review of the MT5 persistence threat model.

## Release boundary

This document is a source audit and test plan, not proof of terminal-level behavior. No live trading, broker execution, external account-data transmission, signed release or production readiness is authorized by this audit.
