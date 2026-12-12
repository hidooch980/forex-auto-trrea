# Meta MGX 5 — Windows engineering build

## Product boundary

Meta MGX 5 is the Windows desktop shell for the existing unified MGX codebase. It is not a replacement implementation of MetaQuotes' proprietary MetaTrader 5 terminal. A licensed official MT5 terminal must be installed separately and connected through a reviewed integration boundary.

## What this first Windows build contains

- The existing local Control Center desktop shell (PyWebView).
- The existing FastAPI backend and Python MGX packages collected into a Windows executable.
- A local loopback backend binding (127.0.0.1) as currently implemented.
- An SHA-256 checksum for the unsigned build artifact.

## Explicitly not included or verified

- MetaTrader 5 terminal binaries, broker login, credentials, or broker-specific proprietary components.
- A completed authenticated MGX Core ↔ EA command channel.
- Multi-terminal discovery/automatic EA deployment.
- Live prices, live news feeds, or broker connectivity.
- MetaEditor compilation, MT5 runtime, Strategy Tester, or broker demo verification.
- Code signing, a production installer, auto-update, or production deployment.

The current Control Center is a local desktop shell around the existing backend. Packaging it does not imply that every MGX capability is already surfaced in the UI or connected to MT5.

## Build

On a Windows 10/11 machine with Python 3.11:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\apps\control_center\desktop\build_windows.ps1
```

Output:
- `apps/control_center/dist/Meta_MGX_5.exe`
- `apps/control_center/dist/SHA256SUMS.txt`

GitHub Actions also builds this unsigned engineering artifact on a Windows runner and retains it as a 14-day workflow artifact. It does not publish a GitHub Release.

## Security and execution policy

- No broker credentials are packaged.
- The desktop backend is bound to loopback, not a public interface.
- No remote server or paid service is provisioned.
- Trading execution remains disabled. The existing EA execution locks remain false.
- Do not use this engineering artifact with a funded or live account.
