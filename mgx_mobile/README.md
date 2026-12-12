# MGX ASI Private LAN Preview (Android)

An independent test APK, not the existing offline preview or a production
release. Supports Android 7.0+. The phone and PC must share a trusted private
network. There is no VPS, account login, cloud relay, installer, or order route.
Only the synthetic desktop preview backend is accepted by the phone UI.

1. On Windows, use the [private LAN preview instructions](../docs/MGX_PRIVATE_LAN_PREVIEW.md)
   to run the Python service and provide a per-installation TLS certificate and
   key. One option with OpenSSL is:
   `openssl req -x509 -newkey rsa:3072 -nodes -days 90 -subj "/CN=MGX-LAN" -out desktop-cert.pem -keyout desktop-key.pem`.
   Generate and keep the key in an owner-only directory; never distribute it.
2. In the local service console, enter `qr` to open a local QR window. This command
   uses Tk (standard Windows Python installer option) and `python -m pip install qrcode==8.2`.
   If the QR window or camera is unavailable, enter `pair` on Windows and paste
   the complete text from your own desktop into the app. Do not send it through
   chats or use an online QR generator.
3. In Android, scan the QR or paste the code, then confirm the private IP. The
   app accepts the exact leaf certificate pin from that code before sending
   credentials. The invitation expires in two minutes and only works once.
4. The dashboard can read the sample balance, equity, margin, position list,
   historical trades, and data timestamp. The phone stores its grant encrypted
   under an app-private Android Keystore key. Updating the desktop certificate
   requires re-pairing.
5. For a demo update request, enter `allow DEVICE_ID` in the local console using
   the ID shown on that phone. The app can queue a verification request once the
   owner opts in. It cannot download or replace the EA; a ticket is not an
   install. Use `revoke DEVICE_ID` on Windows to revoke the grant; forgetting the
   phone locally only removes its copy, not the desktop grant.

Build a debug APK using JDK 17, Android SDK 35 and Gradle 8.9, or download the
`mgx-asi-private-lan-android-preview` GitHub Actions artifact for this branch.
The separate debug application ID cannot upgrade the existing report app.
A CI pass confirms APK build and protocol checks, not an actual Android/Windows
scan, Android Keystore behavior on a specific model, a connection to MT5, or
operational updates. In particular, do not connect the preview to a live account.
