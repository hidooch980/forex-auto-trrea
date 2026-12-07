# MGX MT5 fail-closed lock recovery runbook

## Purpose

The account-wide entry mutex and daily-rollover mutex do not expire automatically. A terminal crash can leave a non-zero lock behind. This is intentional: an automatic timeout could let a paused chart resume after another chart has acquired the lock and submit a duplicate order.

This runbook is a manual recovery control. It is not permission to resume trading or to delete risk-state files.

## Mandatory stop conditions

Do not clear either lock if any of the following is true:

- The terminal may still have another chart or EA instance running for the same account and Magic Number.
- The broker connection, open positions, pending orders, or account history cannot be inspected.
- The durable risk snapshot is missing, corrupt, inconsistent, or its account identity does not match.
- Daily loss latch, peak equity, or initial-risk baselines cannot be reconciled.
- There is any unexplained position, deal, order, balance/equity movement, or journal gap.

If any stop condition applies, leave the lock non-zero and keep new entries disabled.

## Controlled recovery procedure

1. Disable Algo Trading and remove/disable every MGX EA instance for the affected account and Magic Number. Close the terminal only after confirming no other terminal session is operating that same account.
2. Record account login, broker server, account currency, Magic Number, terminal build, current UTC time, and the exact lock key/value. Do not publish this information in a public issue or log.
3. Reconnect in a read-only/manual state. Reconcile all open positions, pending orders and deal history with broker records. Confirm no MGX order request remains in flight.
4. Locate and copy the durable risk snapshot to a protected offline backup. Do not edit, rename, delete, or replace the original. Verify the snapshot's identity and checksum using the reviewed source implementation.
5. Reconcile daily baseline, daily loss latch, historical peak, open risk and each managed position's original risk baseline against account history. Missing or ambiguous evidence means stop.
6. Only after independent review confirms there is no active owner and the snapshot is valid may an authorized operator clear the specific stale terminal Global Variable lock. Never clear all MGX Global Variables and never clear the durable snapshot.
7. Re-enable one EA instance only, with new entries disabled. Confirm state restoration, lock value zero, journal continuity and risk calculations. Keep Algo Trading disabled.
8. Run a demo/Strategy Tester validation and independent review before any separate approval to enable execution. This runbook itself never authorizes live trading.

## Evidence to retain

- Before/after lock key and value (redacted outside the restricted operator record).
- Snapshot file digest and backup location.
- Broker position/order/deal reconciliation record.
- Operator and independent reviewer approvals with UTC timestamps.
- EA journal excerpt showing successful state restoration and no new entry request.

## Known limitations

- MQL5 local snapshot checksum is not a cryptographic signature.
- There is no independent monotonic anti-rollback anchor.
- Local files can be deleted or replaced by a compromised host.
- The recovery process has not been exercised on a real MetaTrader terminal.
- No automatic recovery is implemented. Availability is deliberately sacrificed for duplicate-order prevention.
