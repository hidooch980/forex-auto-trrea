# Control Center — Web + Desktop

The Control Center is a FastAPI dashboard with a PyWebView desktop shell.

## Web dashboard

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` for the public product website, then choose **ورود به پنل** or open `http://127.0.0.1:8000/app` directly for the authenticated trading workspace.\n\n## Installable mobile app (PWA)\n\nThe website includes a Progressive Web App manifest, app icon, service worker, offline shell, and an install prompt. Serve it over HTTPS (or localhost during development), open the site in Chrome/Edge on Android or desktop, then choose **Install app / Add to Home Screen**. Authenticated API responses are deliberately never cached; offline mode only provides the application shell, not live prices or account data.

## User security and roles

Accounts are stored in SQLite at `data/auth.sqlite3`; password hashes use scrypt with per-user random salts. Session IDs are random opaque tokens stored server-side as SHA-256 hashes. Cookies are HttpOnly and SameSite=Strict; the Secure flag defaults on (set `COOKIE_SECURE=false` only for local plain-HTTP development); state-changing authenticated API calls require a per-session CSRF token. Login attempts are throttled persistently per IP/username identity (8 failures in a 5-minute window triggers a 15-minute lockout). API responses are marked no-store and baseline browser security headers are applied.

Roles:
- `admin`: list/create/deactivate users and access all dashboard controls.
- `trader`: view status and decision previews; activate emergency stop.
- `analyst`: view status and decision previews; no write controls.
- `viewer`: view status only.

Only an explicitly provisioned administrator can create accounts. Set these environment variables before the first startup:

```bash
export ADMIN_USERNAME="your-admin-name"
export ADMIN_PASSWORD="use-a-unique-password-at-least-14-characters"
```

No default account or password is created. Keep the admin password in your hosting provider's secret manager; never commit it to GitHub. If an administrator already exists, changing these variables will not overwrite that account.

For HTTPS deployment, keep `COOKIE_SECURE=true` (the default). Set it false only for local HTTP development. Set `AUTH_DB_PATH` to a persistent, writable location and back it up securely. Set `SESSION_TTL_SECONDS` to adjust the session lifetime (default 8 hours). Disable a user from the admin panel to revoke all of that user's sessions.

API:
- `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`
- `GET /api/users`, `POST /api/users`, `PATCH /api/users/{id}/active` (admin only)
- `GET /api/status` (authenticated)
- `GET /api/decision-preview` (admin, trader, analyst)
- `POST /api/emergency-stop` (admin, trader; CSRF token required)
- `POST|DELETE /api/mobile/pairing-sessions`, `GET /api/mobile/devices`, `DELETE /api/mobile/devices/{id}` (admin; MGX Mobile QR pairing)
- `POST /api/mobile/v1/pair/redeem` (one-time QR code), `GET /api/mobile/v1/me`, `GET /api/mobile/v1/status` (paired phone, read-only `mobile:read` bearer token)

### MGX Mobile QR pairing (phase 1)

See `docs/MGX_MOBILE_QR_PAIRING_DESIGN.md`. Pairing is refused until `MGX_MOBILE_GATEWAY_HOST`, `MGX_MOBILE_GATEWAY_PORT` and `MGX_MOBILE_TLS_CERT_SHA256` are set. Optional: `MGX_MOBILE_PAIRING_TTL_SECONDS` (default 120), `MGX_MOBILE_TOKEN_TTL_SECONDS` (default 30 days), `MOBILE_PAIRING_DB_PATH`, `MGX_MT5_COMMON_FILES_DIR`, `MGX_MT5_AUDIT_CSV_PATH`, `MGX_STATUS_STALE_SECONDS`. The LAN TLS listener, desktop QR dialog, EA status export and Android screens are not implemented yet; phone tokens are read-only and can never change a lock or trade.

## Desktop app

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r desktop/requirements.txt
python desktop/app.py
```

The desktop launcher starts the local API on `127.0.0.1:8000` and opens it in a native window.

## Safety and deployment limitations

- No live market prices, broker connection, MT5 order placement or production news-calendar provider.
- Live order execution remains disabled.
- The emergency-stop latch is process-local; it is not a broker-side kill switch.
- Use HTTPS, a reverse proxy, firewall restrictions, persistent encrypted backups and host-level monitoring before remote deployment. Add edge/WAF rate limits, account recovery controls, CSP hardening, audit logging and independent security review before exposing login to the public internet.
- Do not expose the development server directly to the public internet.


## MGX source registry and health APIs

The local control-center backend exposes authenticated source catalogue, source revision history, integrity status and point-in-time caller-reported health APIs backed by `MGXIntegratedStore`. Source registration and observations are admin-only. The API cannot mark providers connected, does not fetch external feeds, and cannot execute trades. See `docs/PERSISTENT_SOURCE_REGISTRY_HEALTH.md` for exact routes and limitations.



## MGX offline provider batch API

The authenticated control center can submit caller-normalized provider batches to the canonical `MGXIntegratedStore`:
- `POST /api/mgx/provider-batches` — admin-only; CSRF protected; accepts only reviewed-source, exact-revision, complete and fully validated batches.
- `GET /api/mgx/provider-batches?after_sequence=...&limit=...` — authenticated read-only batch metadata.
- `GET /api/mgx/provider-records?as_of_utc=...` — authenticated admin/trader/analyst historical replay. Viewer role cannot read raw provider records.

A successful batch write does not create a source-health observation, does not verify a network connection, and does not mark the source CONNECTED. Partial/rejected batches are not persisted. These endpoints accept supplied data only: there is no provider HTTP client, credential handling, polling, scheduler, live data feed, broker connection or order endpoint. All responses preserve `execution_allowed=false`.


Provider batch pagination uses the canonical Phase 3 journal sequence, including non-market events. The response includes `next_after_sequence` and exact `has_more` (determined by a one-event look-ahead); clients must advance using that cursor even when a page contains zero provider batches. Page limits are 1–999 so the journal can safely fetch the look-ahead event. This avoids skipped ranges or stalled readers in a mixed-event journal.


## Authentication database lifecycle

The authentication database is opened in read/write-existing mode during normal startup. A missing, empty, corrupt, or incomplete database is a startup error; it is never silently recreated. For a controlled first-time installation only, set `AUTH_BOOTSTRAP_EMPTY_DB=true` for one startup and provide `ADMIN_USERNAME` and `ADMIN_PASSWORD` (minimum 14 characters). Remove the bootstrap flag after the database is created. Keep `AUTH_DB_PATH` on durable local storage and back it up securely. CI uses an isolated temporary database and the explicit bootstrap flag.

## Meta MGX 5 Windows engineering build

On a Windows 10/11 machine with Python 3.11 and the Microsoft Edge WebView2 Runtime installed:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\desktop\\build_windows.ps1
```

The build produces an **unsigned engineering executable** at `dist/Meta_MGX_5.exe` and a SHA-256 manifest. The same build is run by the Windows GitHub Actions workflow and uploaded as a short-retention engineering artifact; it is not a signed installer or a production-certified MT5 terminal.

On first launch, the desktop app asks the local owner to create an administrator password (minimum 14 characters). The authentication database and MGX journal are stored under the current Windows user's Local AppData directory, not inside the executable. The API binds only to loopback on a dynamically selected local port and the desktop window opens only after its health endpoint responds.

**Current integration boundary:** the desktop shell hosts the existing MGX Control Center. It does not replace or redistribute the proprietary MetaTrader 5 terminal, does not yet connect to broker accounts, and does not place orders. MT5 terminal discovery, authenticated EA transport, account reconciliation, MetaEditor compilation and broker compatibility remain separate release gates. Live and demo execution remain disabled.
