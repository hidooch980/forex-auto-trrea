# MGX EA auto-update (official EX5 only)

The EX5 files on the demo PC can follow `main` without anyone copying files by hand.
Nothing here enables trading: `MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`
and `InpAllowNewEntries=false` are unchanged, and the publisher refuses to publish a commit
where any of them is open.

## Publishing (GitHub Actions)

`.github/workflows/mgx-g2-windows-metaeditor.yml` now also runs on every push to `main` that
touches the EA sources. When the Windows MetaEditor compile (G2) passes, the `publish-main-release`
job runs `scripts/mgx_publish_manifest.py`, which checks that every EX5 compiled with 0 errors, that
its recorded SHA-256 matches the bytes, that the evidence was built from this exact commit, and
that the source still has all three locks closed. It then publishes:

- an immutable pre-release `mgx-main-<first 12 chars of commit>`
- a rolling pre-release `mgx-main-latest` (only moved when the commit is still the head of `main`)

Assets: the four `.ex5` files, `SHA256SUMS.txt` and `mgx_manifest.json` (repo, branch `main`,
commit, G2 run id, build time, per-file SHA-256, size, errors, warnings). The repository is public, so
the assets download without any token.

## Updater on the PC

`mt5/scripts/mgx_autoupdate.ps1` (installed at `C:\Users\MOLLAZEHI\mgx_autoupdate\`) is run every
10 minutes by the Windows task **MGX EA AutoUpdate** (current user, only when logged on, hidden, no
admin). It reads the rolling manifest, then downloads the files from the per-commit release, verifies
every SHA-256, backs up the files it will replace to `C:\Users\MOLLAZEHI\mgx_before_backup\autoupdate_*`,
and replaces each file by copying next to it and renaming over it. A locked file is skipped and
retried next run. It never closes MetaTrader 5, never touches `MGX_RiskState_*` files, global
variables, presets or inputs, and only writes the four allow-listed `.ex5` names. A missing manifest,
no network or a lock held by another run is a logged no-op. Log: `mgx_autoupdate.log` (rotated).

`-DryRun` downloads and verifies but changes nothing. A running chart keeps the build it already
loaded; re-attach the EA (or restart MT5) to load the new file.

Task registration: `mt5/scripts/register_mgx_autoupdate_task.ps1`.
