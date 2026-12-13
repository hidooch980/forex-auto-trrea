# MGX Mobile — going live on the LAN (read-only)

Nothing below is enabled by default. Every step is manual and owner-approved.

## 1. Control Center (admin UI) on the PC

```powershell
cd <repo>appscontrol_center
python -m pip install -r requirements.txt      # includes cryptography for the gateway certificate
$env:PYTHONPATH = ".;..\.."
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000   # admin UI stays loopback-only
```

Open http://127.0.0.1:8000, sign in as admin, open **جفت‌سازی موبایل / Pair mobile**.

## 2. Read-only LAN gateway (separate process, phone routes only)

```powershell
cd <repo>appscontrol_center
$env:PYTHONPATH = ".;..\.."
python -m backend.mobile_gateway --host <PC Wi-Fi IP, e.g. 192.168.100.60> --port 8443
```

* Generates a self-signed certificate once (pinned by the phone through the QR), binds only to the
  given private LAN IP (0.0.0.0 and public IPs are refused) and serves only
  `pair/redeem`, `me` (GET + self-unpair DELETE) and `status`.
* Writes the non-secret `mobile_gateway.json` (host, port, cert SHA-256) next to the pairing DB, so the
  Control Center builds QR codes without extra env vars. Both processes must use the same
  `AUTH_DB_PATH` / `MOBILE_PAIRING_DB_PATH`.
* For EA data set `MGX_MT5_COMMON_FILES_DIR` (MT5 `Common\Files`) and optionally
  `MGX_MT5_AUDIT_CSV_PATH` before starting the gateway. Missing data is shown as NOT_AVAILABLE.

## 3. Windows firewall (owner approval required)

Allow inbound TCP 8443 for the private network profile only, e.g. (elevated PowerShell):

```powershell
New-NetFirewallRule -DisplayName "MGX Mobile Gateway (LAN, read-only)" -Direction Inbound -Protocol TCP -LocalPort 8443 -Profile Private -RemoteAddress LocalSubnet -Action Allow
```

If Windows marks the Wi-Fi as **Public**, a Private-profile rule does not apply; switch that Wi-Fi to
Private (Settings → Network → Wi-Fi → Network profile type) rather than opening the Public profile.
Active VPN clients on the PC can also block LAN traffic. **No router port forwarding.**

## 4. Phone

Install the APK (debug build until release-signing secrets exist), open MGX Mobile, tap **اسکن QR**,
scan the QR within 120 s, confirm. The status screen refreshes every 5 s. **قطع اتصال / Unpair** revokes
the token on the PC and wipes it from the phone; the owner can also revoke from the Control Center.

## 5. Remote access (not enabled)

Only through WireGuard/Tailscale after owner approval: run the gateway with `--allow-overlay` on the overlay
IP and set `MGX_MOBILE_ALLOW_OVERLAY_HOST=true` on the Control Center. The current APK build refuses overlay
hosts (`HostPolicy.ALLOW_OVERLAY = false`); enabling them requires a new reviewed build.

## Known gaps

* The EA does not yet write `MGX_Status_<login>_<magic>.json` (design §3.1), so account/risk/locks/positions/
  consensus show NOT_AVAILABLE until that export lands; RiskState CSVs and the audit tail are shown if configured.
* Proof-of-possession request signing (design §5, phase 2) is not implemented; the token is bearer + pinned TLS.
