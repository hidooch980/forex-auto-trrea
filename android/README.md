# MGX Mobile (Android)

MGX Mobile is the Android companion interface for the single MGX platform. It is not a separate trading engine, a replacement for MetaTrader 5, or a second decision-making core.

## Current implementation boundary

- Native Kotlin + Jetpack Compose application shell.
- Read-only navigation for dashboard, accounts, market research, agents/councils, risk, and reports.
- Explicit disconnected/empty states. No fabricated broker, account, quote, market, risk, or agent data.
- No broker credentials, no trading endpoint, no order-placement UI, and no direct mobile execution path.
- No Gateway or live data API is implemented. Until the secure MGX Gateway is designed, built, reviewed, and deployed, the app must remain disconnected.

## Build

The Android workflow builds a debug APK on pull requests and on approved workflow dispatch. The release workflow is separate and requires protected environment signing secrets and an explicitly created stable release tag. Do not create a release tag or publish an APK without owner approval.

Build locally with JDK 17 and Gradle 8.9:

```bash
gradle --no-daemon -p android :app:assembleDebug
```

## Architecture

- The only decision authority is MGX Central Core.
- Windows Meta_MGX_5 integrates the official licensed MetaTrader 5 terminal(s) with MGX.
- Android is a companion client. It will consume shared, versioned MGX contracts through a future authenticated and encrypted Gateway.
- Offline/cached values, when introduced, must carry provenance, as-of time, and an explicit stale/offline state.
- Mobile approval requests never bypass MGX Core authorization, account identity checks, replay protection, or risk/compliance vetoes.

## Not yet implemented

Secure Gateway, account authentication, broker/terminal integration, live market feeds, push notifications, biometric owner approval, encrypted cache, signed app update client, release signing, device tests, and production APK distribution.

The project build does not deploy a server or provision paid infrastructure.
