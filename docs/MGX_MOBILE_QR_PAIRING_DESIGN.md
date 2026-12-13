# MGX Mobile — QR Pairing Design (read-only companion)

- Design ID: MGX-DESIGN-MOBILE-QR-001
- Status: PHASE 2 (partial) IMPLEMENTED IN SOURCE: Control Center Pair-mobile page, LAN TLS gateway runner (backend/mobile_gateway.py), phone self-unpair, Android scanner/pinned client/Keystore token/status screens; see docs/MGX_MOBILE_GO_LIVE.md. Still missing: EA status JSON export, proof-of-possession. Previously: PHASE 1 IMPLEMENTED IN SOURCE (Control Center backend pairing + read-only status API). EA status export, QR display in the desktop window or on the EA chart, the LAN TLS listener and Android screens are PHASE 2 and are **not implemented**.
- Date: 2026-12-13
- Related: `docs/MGX_MOBILE_ARCHITECTURE_DECISION.md` (M2 read-only dashboard, M4 secure gateway), `mt5/docs/MGX_EA_DATA_CONTRACT.md`
- Owner request: «اپلیکیشن سیستم و کارایی را ببیند؛ با QR در اکسپرت و اسکن توسط اپلیکیشن همه چیز بیاید.»

## 1. Goal and boundary

The owner scans a QR code once and the MGX Mobile app then shows the PC's MGX/EA state: account, risk and drawdown, locks, SGB (Sarmayegozar-e Bartar) prop-rule status, device ID, performance/trade statistics and audit events.

Hard boundary (unchanged by this design):

- The phone is **read-only**. It cannot change a lock, open/close/modify a trade, unpause, reset a drawdown lock or change EA inputs.
- Execution locks remain closed: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, `execution_allowed=false`. Every mobile response carries `execution_allowed: false`.
- Any future mobile control (for example an M5 approval) must go through MGX Central Core and the existing lock gates, and is out of scope here.
- Missing, stale or unreadable data is shown as `NOT_AVAILABLE`, `STALE` or `INVALID`, never filled in.

## 2. What already exists (audit, 2026-12-13, `main` @ `3e5b1bf2`)

| Area | State |
|---|---|
| Mobile ADR | Accepted. Android = read-only companion; gateway (M4) "not implemented". |
| Android app (`android/`) | Kotlin/Compose shell (`MainActivity.kt`, `UpdateManager.kt`), disconnected empty states, no gateway/API client, no QR scanner. |
| Control Center backend (`apps/control_center/backend`) | FastAPI, SQLite users + opaque server-side sessions (scrypt, SHA-256 token hashes, CSRF, persistent login throttling). The desktop launcher binds **loopback only** (`127.0.0.1`, ephemeral port), plain HTTP. |
| Windows primitives (`apps/control_center/desktop`) | DPAPI wrapper for a gateway transport key, Named Pipe server with peer identity, owner-only storage ACL helper, keyed MT5 account fingerprint. Not wired into a LAN listener. |
| EA state exports | `Common/Files/MGX_RiskState_<login>_<magic>_<scope>.csv` (pipe, V3 SHA-256 checksum, no timestamp); `MQL5/Files/MGX_Audit_<magic>_<symbol>_<tf>.csv` (`time_server,symbol,magic,event,details`); deal-evidence and order-lifecycle CSVs. Python validators exist (`mgx/mt5_risk_state_ingest.py`, `mgx/mt5_audit_ingest.py`). **No status/heartbeat JSON export exists.** |
| QR library | None in any requirements file. Phase 1 adds a dependency-free encoder (`backend/qr_encoder.py`). |

## 3. End-to-end data path

```
MT5 EA (chart)                    Control Center (same PC)                     MGX Mobile (phone)
───────────────                   ─────────────────────────                    ──────────────────
OnTimer (throttled, e.g. 5 s) ──► Common\Files\MGX_Status_<login>_<magic>.json
existing RiskState CSV ─────────► read + checksum-validate  ──┐
existing Audit CSV ─────────────► validate, last 20 rows    ──┼─► GET /api/mobile/v1/status ──HTTPS(pinned)──► dashboard
                                                              │   (Bearer device token, scope mobile:read)
Owner (admin) ─► POST /api/mobile/pairing-sessions ─► QR ─────┘          ▲
                                                     │ scan              │ POST /api/mobile/v1/pair/redeem
                                                     └───────────────────┴── code + phone public key + name
```

### 3.1 EA status file (phase 2; the EA side is not implemented)

`MGX_Status_<login>_<magic>.json` in `Common\Files`, written atomically (temp file + `FileMove`) from `OnTimer` at most every 5 s, never in non-visual Strategy Tester runs. UTF-8 JSON, ≤ 64 KiB:

```json
{
  "schema": "MGX_STATUS_V1",
  "generated_at_utc": "2026-12-13T18:40:05Z",
  "account":    {"login": 0, "server": "", "currency": "USD", "balance": 0, "equity": 0, "floating_pl": 0, "margin_level": 0, "profile": "DEMO", "hedging": true},
  "risk":       {"daily_dd_pct": 0, "daily_dd_limit_pct": 0, "total_dd_pct": 0, "total_dd_limit_pct": 0, "open_risk_pct": 0, "durable_state": "OK"},
  "locks":      {"execution_build_enabled": false, "start_enabled": false, "allow_new_entries": false, "paused": true, "daily_lock": false, "drawdown_lock": false},
  "prop_rules": {"preset": "SGB_PLAN_B", "daily_headroom_pct": 0, "total_headroom_pct": 0, "open_risk_headroom_pct": 0, "weekend_guard": "ON"},
  "device":     {"device_id": "", "terminal_build": 0},
  "performance":{"closed_trades": 0, "win_rate_pct": 0, "net_profit": 0, "profit_factor": 0, "open_positions": 0}
}
```

The field names above are the proposed contract. The phase 1 backend reader already enforces: `schema == MGX_STATUS_V1`; a timezone-aware `generated_at_utc` (FRESH ≤ `MGX_STATUS_STALE_SECONDS`, default 30 s; otherwise STALE; more than 5 s in the future = FUTURE_TIMESTAMP); an allowlist of six sections with flat scalar fields only. It **overrides** `execution_allowed` to `false` whatever the file says. Absent sections are returned as `NOT_AVAILABLE`. The file is local, unauthenticated evidence; the app labels it "local EA export, unverified".

## 4. QR payload

```
mgx://pair?v=1&host=192.168.1.20&port=8443&fp=<64 hex SHA-256 of gateway TLS cert>&code=<26-char base32, 128-bit>&dev=<control-center installation id>&exp=<unix seconds>
```

| Key | Meaning |
|---|---|
| `v` | Payload version (`1`). The app must reject unknown versions. |
| `host`, `port` | LAN gateway address (from `MGX_MOBILE_GATEWAY_HOST` / `MGX_MOBILE_GATEWAY_PORT`). |
| `fp` | SHA-256 of the gateway's DER certificate (`MGX_MOBILE_TLS_CERT_SHA256`). The app pins it and never trusts the system CA store for this host. |
| `code` | One-time pairing code, 128 bits from `secrets`. Stored only as SHA-256. |
| `dev` | Random, non-secret Control Center installation ID (`cc-…`), so the app can tell PCs apart. Not a hardware ID. |
| `exp` | Expiry; default TTL 120 s (`MGX_MOBILE_PAIRING_TTL_SECONDS`, 30–300). |

Never in the QR: passwords, API keys, session cookies, CSRF tokens, device bearer tokens, broker credentials. Pairing fails closed (HTTP 409 `mobile_gateway_not_configured`) if host, port or fingerprint is unset or malformed, so a QR is never produced with invented coordinates.

## 5. Pairing exchange

1. The owner signs in to Control Center (admin role) and presses **Pair phone** → `POST /api/mobile/pairing-sessions` (session cookie + CSRF). The backend cancels any older pending code of that admin, stores the new code hash with its TTL, and returns the URI plus the QR as SVG and PNG.
2. The app scans the QR, checks `v` and `exp`, opens TLS to `host:port` and **aborts unless the server certificate SHA-256 equals `fp`**.
3. The app generates a key pair in Android Keystore (Ed25519 or P-256, non-exportable) and posts `{code, device_name, public_key}` (DER SPKI, base64) to `POST /api/mobile/v1/pair/redeem`.
4. Inside one SQLite `BEGIN IMMEDIATE` transaction the backend checks the rate limits, looks up the code hash, requires not consumed / not cancelled / not expired, marks it consumed, and inserts a device row with the public-key SHA-256, the token **hash**, scope `mobile:read` and an expiry (default 30 days, `MGX_MOBILE_TOKEN_TTL_SECONDS`). The plaintext token is returned once.
5. The app keeps the token in Keystore-encrypted storage and calls `GET /api/mobile/v1/status` with `Authorization: Bearer …`.
6. The owner manages phones: `GET /api/mobile/devices` (no token material returned), `DELETE /api/mobile/devices/{id}` (immediate revocation), `DELETE /api/mobile/pairing-sessions` (cancel a displayed QR).

Limits: at most 5 active phones. Failed redeems: 5 per source address and 20 globally per 5 minutes; either budget triggers a 15-minute block, and a blocked source is refused even with the correct code.

Phase 2 hardening: proof-of-possession. Each status request is signed with the phone key (timestamp + nonce) and verified against the stored public-key fingerprint, so a copied bearer token alone is useless.

## 6. Read-only scope

`mobile:read` is the only scope that exists; the database column has `CHECK(scope = 'mobile:read')`.

| Allowed (GET) | Not possible |
|---|---|
| `/api/mobile/v1/me`: own device record | Change any lock, unpause, reset drawdown |
| `/api/mobile/v1/status`: terminals (account, risk, locks, prop_rules, device, performance), RiskState files, audit tail | Trade, close, modify, emergency stop |
| | Any Control Center owner/admin route (a bearer token is not a session cookie → 401) |

Enforcement: `require_mobile_read_scope` rejects every non-GET/HEAD method with 403; tests assert that every route using it is GET-only and that owner routes refuse the bearer token; `build_mobile_gateway_app()` contains only the three phone routes, so the LAN listener cannot expose admin endpoints.

## 7. Network options

| Option | How | Pros | Cons |
|---|---|---|---|
| **A. Same Wi-Fi LAN (default)** | Separate uvicorn TLS listener on the PC's LAN IP serving only `build_mobile_gateway_app()`; self-signed cert pinned via the QR | No cloud, no cost, nothing exposed to the internet | Works only on the home/office network; the IP can change (re-pair or use an mDNS name) |
| B. Private overlay VPN (WireGuard / Tailscale) | Phone and PC on the owner's private network; QR `host` = overlay name/IP | End-to-end encrypted, no open ports, device ACLs, revocable | Coordination service (Tailscale) or self-managed keys (WireGuard); app on both ends |
| C. Outbound relay / tunnel (Cloudflare Tunnel, or an owner VPS) | PC dials out; relay forwards | Works anywhere | Relay sees metadata (or traffic unless end-to-end), new internet-facing surface, operations/hosting cost |
| D. Router port forwarding | | | **Rejected**: exposes the PC directly to the internet |

**Recommendation:** A now. For remote access later, **B (WireGuard/Tailscale)**: it keeps pinned TLS and the same read-only API, adds no public endpoint, and needs no code change beyond the QR `host`. Use C only with owner approval of the hosting and an end-to-end design. Nothing in this section is implemented or provisioned.

## 8. Where the QR is shown

| Path | Assessment |
|---|---|
| **Control Center desktop window shows the QR (recommended)** | The code is created behind admin login + CSRF, shown on screen for ≤ 120 s, and never written to disk. Uses the encoder delivered in phase 1. |
| EA chart renders the QR (`ResourceCreate` bitmap) | Needs a pure-MQL5 QR encoder (~500 lines, untested in MetaEditor) and a hand-off file in `Common\Files` that any process of the Windows user, and any other EA, can read; a one-time code in a shared file is a weaker secret store. It also adds work to the EA, which must stay minimal and safe. |

**Recommendation:** render the QR in Control Center. The EA dashboard shows only a **Mobile** row (paired-phone count, pairing window open/closed, device ID), read from a non-secret file written by Control Center (`MGX_MobileLink_Status.json`: counts and timestamps only, never the code). If the owner still wants the QR on the chart, an optional phase 2b can add the MQL5 encoder, reading the code from a file that Control Center deletes on redeem or expiry. This is not recommended as the first step.

## 9. Threats and mitigations

| Threat | Mitigation |
|---|---|
| QR photographed or screen-shared by someone else | 120 s TTL; single use (first redeem wins; an unexpected phone appears in the device list and the owner revokes it); a new QR cancels the previous one; the owner can cancel a displayed QR; at most 5 phones. |
| Replay of a captured code | Consumed atomically in one transaction; expired, cancelled and used codes fail with the same error (no oracle). |
| Brute force of codes | 128-bit code; per-source and global failure budgets with 15-minute blocks. |
| LAN sniffing / ARP spoofing / rogue access point | TLS with the certificate pinned from the QR; the app refuses any other certificate and sends no token before pinning succeeds. |
| Stolen or lost phone | The owner revokes it in Control Center (immediate 401); tokens expire (30 days default); Keystore + device lock; phase 2 proof-of-possession binds requests to the non-exportable key. Even a valid token is read-only. |
| Theft of the PC database | Only SHA-256 hashes of codes and tokens are stored; POSIX mode 0600; on Windows the existing owner-ACL helper is applied in phase 2. |
| Malicious or forged status file | Strict schema, size limit and allowlist, freshness labels, `execution_allowed` forced to false, data labelled unverified. |
| Secrets in logs | Codes and tokens are never logged; error details are fixed reason strings. |

## 10. Phase 1 deliverables (this PR)

- `backend/qr_encoder.py`: dependency-free QR encoder (byte mode, versions 1–40, L/M/Q/H, SVG/PNG), verified offline against an independent decoder.
- `backend/mobile_pairing.py`: sessions, redeem, rate limits, device tokens, list/revoke.
- `backend/mobile_api.py`: phone routes, status reader, gateway-only app factory.
- `backend/app.py`: admin routes to create/cancel a pairing session and list/revoke devices.
- `tests/test_mobile_pairing.py`: TTL, single use, rate limit, revocation, read-only scope, no secrets in the QR, N/A status.

## 11. Phase 2 (not implemented)

1. EA: throttled `MGX_Status_<login>_<magic>.json` export (atomic, off in non-visual tester runs) and a "Mobile" row on the dashboard.
2. Control Center desktop: **Pair phone** dialog with the QR and a countdown, device list with revoke.
3. LAN TLS listener: self-signed certificate generation, private key protected with DPAPI, storage ACL, serving only `build_mobile_gateway_app()`; Windows firewall rule scoped to the private network profile.
4. Proof-of-possession request signing.
5. Android: CameraX/ML Kit QR scan, pinned OkHttp client, Keystore key and token storage, and screens for Status, Risk & Drawdown, Locks, Prop rules (SGB), Performance, Audit, and Paired PC settings.
6. Optional: MQL5 QR encoder for chart display (not recommended first).
7. Remote access through WireGuard/Tailscale after owner approval.
