# MGX + ASI offline preview

Experimental binaries are built on the isolated preview branch by GitHub Actions.
They are not production releases and contain no broker or MT5 integration.

1. Download the Windows preview artifact. The unsigned EXE runs a synthetic
   signed MGX dossier through the local ASI review pipeline, verifies journal
   integrity, and checks that a duplicate is rejected after reopening SQLite.
   It exports a JSON report. With no arguments it opens the desktop UI; the
   noninteractive form is `MGX_ASI_Offline_Preview.exe --report report.json`.
2. Download the Android preview artifact. This separate debug APK requires
   Android 7 or newer and declares no network or installer permission. Copy
   the JSON report to the phone and select it with the app's file picker.
   It displays only the supported synthetic schema and does not attest provenance.
3. Check the SHA-256 files in the artifacts. No live data, VPS, credentials,
   order execution, background service, or EA changes are needed.

Smoke test from the repository root after installing `./asi_core`:
`PYTHONPATH=. python asi_preview/desktop.py --report report.json`.

## Existing Windows Control Center

After installing `./asi_core` in the local Control Center environment, sign in
to the existing panel and open the MGX page. **MGX + ASI Offline Review** uses
the same report generator as the preview EXE. Only signed-in users can call
the report route, and the route will show only synthetic, non-execution results.
Exported reports can be opened by the preview APK. This does not enable phone
network access or expose the Control Center beyond its existing local binding.
