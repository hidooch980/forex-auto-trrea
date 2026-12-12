# Private Android pairing for each EA installation

## Intended user flow
1. The authenticated owner opens **My device / دستگاه من** in the local Windows
   panel and selects the account already bound to this installation. The
   phone is not allowed to select an arbitrary account ID.
2. The Windows panel shows a locally generated QR. The same full code can be
   copy/pasted if the camera is unavailable. The QR carries one high-entropy
   invite, the private HTTPS address and the SHA-256 TLS certificate fingerprint.
   The invite expires in 120 seconds and can only be redeemed once.
3. One APK serves everyone. Each paired device gets its own revocable credential
   for one installation and account. The same APK does not make users share
   data. Show balance, equity, margin, open positions, recent history and risk
   with the last sample time and prominent stale/synthetic labels.
4. **Update EA** is optional: the local owner gives a specific paired device
   permission. The phone can request official demo update verification for its
   own installation. An update request contains no arbitrary URL, file or
   order, and queues at most one update per installation. A Windows worker
   must independently validate a trusted signed package and stage it. A paired
   phone may never replace an active EA, change risk limits or issue orders.

## What this branch implements
- File-backed transactionally consumed invites, token digests, immutable
  installation scope, owner revocation, per-device permission and a local
  demo-request queue.
- A filtered read-only account report projection accepting only a server-side
  matching snapshot, validated with synthetic account data. No raw broker
  data, account password or trade ticket is returned.
- QR payload format, not a publicly displayed QR image: never log or publish
  a credential-bearing QR or send it verbatim to support.

## Before on-device rollout
- Wire trusted local desktop authentication into provisioning and issuing the
  invite, and derive endpoint, TLS certificate hash, owner and account binding
  on the server. Keep the desktop admin interface loopback-only.
- Attach the private HTTPS phone endpoint with Android certificate fingerprint
  verification before sending the token, Keystore protection, rate limits,
  registry file permissions and a revocation screen. Same private Wi-Fi is
  the first target; no Internet port and no VPS. Re-pair on TLS key rotation.
- Connect the existing read-only MT5 account adapter, and connect only the
  demo-request queue to a vetted Windows staging worker. Check exact version,
  signature, expiry, all path boundaries and operator deployment controls.
- Verify with two real test installations, two separate phones and demo-only
  accounts. An API route, APK camera screen, Windows worker, and live account
  connection are **not implemented or deployed by this branch**.
