# MGX private LAN transport preview

This is a testable desktop/phone protocol, not a released Android app or an
MT5 installer. It runs only when invoked explicitly. It does not discover MT5,
read a broker account, replace an EA, change a firewall, or use a VPS.

## Try with synthetic data

On the computer, choose the actual IPv4 of its trusted private Wi-Fi. You need
a certificate and corresponding private key. Use separate certificates per
installation; never place keys or tokens in the repository or release files.
Treat the invitation itself as a secret: scan/read it directly from the trusted
desktop, rather than forwarding it via chat.

```powershell
python -m mgx.mobile_lan_preview --private-ip 192.168.1.25 --port 9443 --cert .\desktop-cert.pem --key .\desktop-key.pem --state-dir "$env:LOCALAPPDATA\MGX\LanPreview"
```

The example IP is illustrative. The server refuses public and wildcard
binds, and refuses public source addresses. Private IPs alone are not a guarantee
of a trusted network: use the same trusted Wi-Fi, do not port-forward it, and
do not enable it on public/shared Wi-Fi. If rules are needed later, scope them
to the private network and this service. Do not copy the registry or key across
installations. Use a private, local, nonshared directory and certificate key ACL.

Local commands: `pair` issues a single-use two-minute code; `allow DEVICE_ID` lets
that paired device queue a demo verification; `disable DEVICE_ID` removes the
permission and cancels its pending queue item; `revoke DEVICE_ID` also revokes
account viewing. The pairing reply supplies the device ID. Keep the PIN/key
identity stable; plan re-pairing when replacing the certificate. `quit` stops
listening. No web route issues invitations or changes device permissions.

The reference client in `mgx/mobile_lan.py` checks the exact SHA-256 leaf
certificate fingerprint **before sending an invitation or bearer**. This
client is intentionally restricted to this private discovery protocol, cannot
follow redirects and does not change application-wide TLS trust. The two
machines must be able to reach each other on the LAN.

## Protocol

| Operation | Request | Result |
| --- | --- | --- |
| Pair | `POST /mobile/v1/pair`, JSON `{"invite":"…"}` | `201` with device ID, bearer and expiry |
| See bound report | `GET /mobile/v1/account`, bearer, no parameters | `200` with the account projection, timestamps and freshness |
| Queue a demo verification | `POST /mobile/v1/demo-update`, bearer, no body | `202` with a ticket or already-queued status, no execution |

All authorization is checked locally. Reports are bound to owner, installation
and account from the registry; the phone cannot choose the account or any
update file/URL. Authentication failures are generic. A malformed or unavailable
account report is not replaced by somebody else's data. Responses forbid caching.
The shipped CLI reports a clearly identified synthetic example only. A successful
`202` means queued, **not** downloaded, staged or installed.

## Tests and remaining gates

```bash
python -m unittest mgx.tests.test_mobile_pairing mgx.tests.test_mobile_lan -v
```

The TLS integration tests use actual loopback TCP connections, with address
binding remapped only for portability. They check wrong-pin rejection before
invite submission, one-time pairing, two owner scopes, revoked tokens, no
browser credentials/admin routes, and opt-in/idempotent demo queuing. They do
not prove connectivity on a particular Windows network.

Before release: add the separate app viewer with QR/manual code and Keystore;
an authenticated desktop integration and private certificate provisioning;
an opt-in exact-account MT5 data adapter; and a signed demo-package worker
that checks scope again before staging. Test on a real Windows/Android pair and
two isolated accounts. Neither domestic nor cross-network availability has
been tested. No live EA replacement belongs to this preview.
