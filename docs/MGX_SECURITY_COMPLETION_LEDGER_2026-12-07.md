# MGX Security Completion Ledger — 2026-12-07

## Scope and assurance level

This ledger records source-level security work for Stage A (offline/research-only). It does not certify production security, broker execution safety, profitability, or compiled MQL5 behavior. A passing GitHub Actions run validates the tested source on that commit only.

## Implemented in reviewed work branches

### Stage A execution hard lock (PR #79)
- Compile-time `MGX_EXECUTION_BUILD_ENABLED=false` gate.
- New broker order submission is denied at the entry boundary.
- Position modification and EA close controls are blocked in Stage A.
- Panel reports execution/position actions as locked.
- Source tests assert the gate precedes all known CTrade mutation calls.
- This remains a source-level guarantee until MetaEditor compilation and terminal behavior are independently verified.

### Input and privacy hardening (PR #80)
- CSV headers must contain required columns, may contain only the optional legacy `broker_server` field, and may not contain duplicate names.
- Unknown fields (including account/identity fields) are rejected before rows are processed.
- Rejected rows no longer persist raw input values in the journal; only a reason and stable row digest remain.
- Broker-server identity is restricted to a conservative safe-character set to reject formula/control injection.
- Regression tests cover unknown sensitive columns, duplicate headers, raw-row minimization, spreadsheet-formula-like identity values, and all EA trade mutation call sites.

## Known security blockers — not represented as fixed

| Area | Current evidence | Required closure evidence |
|---|---|---|
| Durable risk-state authenticity | Snapshot checksum is a custom non-cryptographic checksum. It detects accidental corruption but does not authenticate data against a local attacker who can edit the file and recompute the checksum. | OS-backed protected key or independently authenticated signature/MAC, plus threat-model review and tamper tests. Do not claim tamper-proof storage before this exists. |
| Anti-rollback | Snapshot is local; no independent monotonic counter or external immutable anchor exists. | Protected monotonic state or separately controlled external anchor, restore/rollback tests. |
| Local file protection | Risk snapshots and audit files are local terminal files. Their confidentiality and access control depend on the host OS/user profile. | Documented restrictive OS ACLs, encryption-at-rest decision, backup/restore and multi-user tests. |
| MT5 compilation/runtime | No MetaEditor compile, EX5 artifact, terminal restart, Strategy Tester or broker demo test has been completed. | Exact-source MetaEditor compile with zero errors, artifact hash/manifest, terminal tests and demo forward validation. |
| CI supply chain | Workflow dependencies include mutable action tags and unpinned Python package installation. | Pin actions to verified full commit SHAs; use a reviewed, locked dependency set with hashes; validate least-privilege workflow permissions and artifact provenance. |
| External bridge proposals | Legacy PR #1 and PR #6 contain a fixed external MT5 destination and account/market data payload; they are not part of main and must not be merged as-is. | Rebuild only with explicit endpoint allow-listing, TLS verification, data minimization, credential protection, replay protection, authenticated identity, audit and explicit user approval. |
| Independent review | No independent security/risk reviewer has signed off the complete EA, storage and CI threat model. | Independent review with findings and closure evidence. |

## Non-negotiable Stage A rules

- No live broker order submission, position modification or EA-driven close action.
- No network egress or external account-data transmission.
- Fail closed on missing, stale, malformed, contradictory or unauthenticated evidence.
- Do not silently initialize or lower historical risk state after missing/corrupt state.
- Keep PRs in Draft until exact-head CI and diff review pass. Do not merge automatically.
- Treat source-level tests as source evidence only, not compiled terminal verification.

## Current PR state at audit time

- PR #79: Stage A execution lock; Draft, open, not merged.
- PR #80: CSV privacy/schema hardening and expanded source tests; Draft, open, stacked on PR #79, not merged.
- Main remains unchanged by these two PRs.


## CI and release workflow hardening (PR #81 / PR #82)

- Primary Python and MT5 source workflows pin checkout, setup-python and upload-artifact to immutable full commit SHAs verified against the official GitHub tag refs.
- MGX broker-intelligence and registry workflows pin checkout/setup-python and disable persisted checkout credentials.
- Android workflow removes workflow-wide write permission: debug builds receive `contents: read`; only the tag-gated signed-release job receives `contents: write`.
- Android workflow pins checkout, setup-java, Gradle setup (dereferenced from the signed v4.4.3 annotated tag), upload-artifact and release publication actions to full commit SHAs.
- All reviewed checkout steps set `persist-credentials: false`.

### Remaining CI/release blockers

- Python package installation still resolves unpinned package versions; no hash-locked, fully reproducible Python dependency lock has been established.
- Android release depends on repository tag protection / restricted tag creation. This must be configured and verified in repository settings; a workflow cannot prove that only authorized maintainers can create release tags.
- Android Gradle plugin and Kotlin versions are declared, but a full dependency verification/lock and Gradle distribution checksum policy has not been independently completed.
- The Android debug build workflow is currently being exercised by PR #82; no build success is claimed until the job completes.
- PR #81 and PR #82 remain Draft and unmerged. PR #80 and PR #79 also remain Draft and unmerged. Main is not changed by these stacked security branches.

## Security assurance boundary

The current work closes several source and CI configuration weaknesses but does not establish a production security certification. In particular, a non-cryptographic checksum is not an authenticity control; local files remain subject to host compromise; anti-rollback is not anchored outside the terminal; and the MQL5 file locking/recovery semantics still require real-terminal testing.


## Python dependency pinning and update automation (PR #84)

- Added `requirements-ci.txt` with exact versions for the Python 3.11 CI package set, including transitive dependencies observed in the successful CI install.
- CI installs from this exact-version file rather than resolving floating latest package versions on each run.
- pip cache is keyed to `requirements-ci.txt`.
- Dependabot weekly update checks are configured for Python, Android Gradle and GitHub Actions. Updates remain review-only; no auto-merge is configured.

### Remaining supply-chain assurance limits

- The Python requirements file pins versions but does not yet include SHA-256 hashes for every allowed distribution. It is not a `--require-hashes` lock and should not be described as artifact-authenticated or fully reproducible.
- Repository rulesets API returned an empty list at audit time. No repository rulesets were visible/configured through that endpoint.
- Branch-protection read returned HTTP 403 for the connected integration, so required-review, status-check and tag-protection settings could not be independently verified. Do not claim they are enabled.
- Android dependency verification metadata and Gradle wrapper distribution checksum enforcement remain outstanding.
- PR #84 exact-head push workflow #47791822558 passed for the same Python CI and dependency content on its earlier stacked branch; the new rebased branch must rerun CI because it includes PR #82's final keystore-cleanup commit.


## Android signed-release fail-closed controls (PR #85)

- Signed releases now run only for a tag-push event with a SemVer-like `vMAJOR.MINOR.PATCH` tag.
- Release tags must be annotated tags and must resolve to a commit reachable from `origin/main`.
- The signed-release job targets the `mgx-production-release` GitHub Environment.
- Signing secrets use new environment-specific names (`MGX_RELEASE_*`); legacy repository-level `ANDROID_*` secrets are not referenced by the workflow.
- Signing key file creation uses restrictive umask; only the keystore path is written to the job environment. Passwords and aliases are scoped to the build step, and the temporary key is removed with an always-run cleanup step.
- Added source-contract tests for job permissions, environment gate, tag validation, secret scope, key cleanup and immutable action SHAs.

### External configuration still required

- Configure the `mgx-production-release` GitHub Environment with required reviewers / deployment protection and add the four `MGX_RELEASE_*` secrets as **environment secrets only**. This configuration is outside repository source and was not verifiable through the available GitHub integration.
- Until that environment is configured and independently verified, signed release must be treated as blocked. The workflow fails closed if the new environment secrets are absent.
- Repository tag rules / restricted tag creation remain unverified. Annotated-tag and main-ancestry checks reduce accidental or off-main releases but do not authenticate the tag creator.
- No signed APK is built or published by this PR's pull-request CI.


## Cross-chart account lock race hardening (PR #86)

- Removed the 15-second automatic takeover from the account-wide entry mutex. A second chart cannot seize the lock merely because the first chart was paused or delayed; the entry lock must be exactly zero and is acquired/released with compare-and-swap.
- Removed timeout takeover from daily rollover serialization for the same pause/resume race.
- Invalid negative/non-finite account entry-lock values now fail closed and mark runtime state unhealthy.
- A non-zero stale lock is deliberately not auto-cleared. After a terminal crash, the operator must inspect broker orders/positions and risk state before manually recovering the lock. This trades availability for avoiding duplicate or concurrent account-wide order submission.
- Added regression assertions that neither lock is reclaimed based on elapsed local wall-clock time.
- Source/CI tests verify code structure only; actual MT5 Global Variable scheduling, terminal crash and multi-chart concurrency still require terminal-level tests.


## EA runtime parameter validation (PR #86)

- OnInit now rejects non-finite numeric inputs (NaN/Inf) across lot sizing, margin, daily/drawdown/open-risk limits, RSI bounds, ATR/RR and position-management thresholds.
- Added upper bounds for percentage risk limits and rejects negative deviation/offsets, invalid stop distance, fixed lots above configured maximum, and unknown lot-sizing enum values.
- Regression tests assert these validation boundaries. MetaEditor compile and terminal-level parameter fuzzing remain outstanding.

## Lock recovery trade-off

- Account-entry and daily-rollover locks no longer use automatic time-based takeover. This prevents a delayed or paused chart from resuming after another chart has stolen its lock.
- A non-zero stale lock can block activity until an operator verifies account state and performs controlled recovery. This is intentional fail-closed behavior, not an automatic recovery feature.


## Durable risk-state identity scope correction (PR #86)

- Risk snapshot identity now includes account currency in addition to account login, Magic Number and broker server.
- The EA and one-time initializer use the identical scope-hash algorithm; a regression test checks both implementations remain byte-for-byte identical.
- This intentionally changes the risk-state filename scope. Any pre-existing snapshot created under the older identity will not be silently adopted; it must be reviewed and reinitialized through the explicit, confirmed initializer using a verified historical peak.


## Signed APK identity verification (PR #86)

- Release workflow now requires the protected environment variable `MGX_RELEASE_CERT_SHA256` containing the expected 64-hex SHA-256 certificate fingerprint.
- After Gradle creates the release APK, `apksigner verify --verbose --print-certs` must succeed; the extracted signer certificate fingerprint must exactly match the protected environment variable before the APK is copied into the release bundle or published.
- The release checklist now requires this environment variable alongside the environment-only signing secrets.
- The fingerprint is not yet configured or verified in GitHub Environment settings; signed release remains blocked until that configuration is completed.


## Python and GitHub Actions supply-chain guard tests (PR #86)

- Python CI installs the exact-version requirements file with `--only-binary=:all:`, refusing source distributions and their build-time code execution.
- Added repository-wide source tests that inspect every workflow for immutable full-SHA action references, disabled checkout credential persistence, absence of `pull_request_target`, and exact-version Python requirements.
- Added the new test to the MT5 source evidence bundle.
- These checks improve source-level policy enforcement; package artifact hashes are still not pinned and repository-side protections still require settings-level verification.


## Complete EA floating-input and timeframe validation (PR #86)

- Re-audited every `input double` / `input float` declaration in the EA and confirmed each is checked for a finite value in `OnInit`.
- Added a runtime validation gate requiring `PeriodSeconds(InpSignalTimeframe)>0`, so invalid timeframe enum values cannot reach indicator creation.
- Added regression tests that automatically enumerate every floating input and require a corresponding finite-value check, preventing future inputs from silently bypassing validation.
- CI source checks do not replace MetaEditor compilation or terminal parameter-fuzz testing.


## Rejected MT5 row metadata minimization (PR #86)

- Final review found that rejected-row payloads still retained raw source, broker-server and symbol values even though the full raw row had been removed.
- Rejected events now persist only the validation reason and row digest; their subject is the fixed constant `MT5_TERMINAL:REJECTED`, never attacker-controlled row text.
- Regression test injects untrusted source/server/symbol values and asserts none are retained in the event payload or subject.
- The row digest remains a one-way identifier, not anonymization; it may still permit correlation of repeated identical input rows.


## Manual stale-lock recovery controls (PR #86)

- Added `docs/MGX_MT5_FAIL_CLOSED_LOCK_RECOVERY.md` describing stop conditions, account/position/order reconciliation, protected snapshot backup, independent review, single-instance restoration and evidence retention.
- The runbook explicitly forbids clearing all terminal Global Variables or deleting the durable snapshot and does not authorize live trading.
- Recovery remains manual and untested on a real terminal; this documentation does not remove the operational dependency.


## Account-scope fail-closed initialization (PR #86 follow-up)

- EA initialization now refuses to start when account login, broker server, or account currency is unavailable, or when Magic Number is zero.
- This prevents the risk manager from creating or using a risk-state namespace that is not uniquely scoped to a real account/instrument strategy identity.
- A source regression test checks all four conditions. Runtime behavior still requires MetaTrader/MetaEditor verification.


## Market quote arithmetic overflow guard (PR #86 follow-up)

- Midpoint derivation now uses `bid + (ask - bid) / 2` rather than `(bid + ask) / 2`. This avoids intermediate overflow when both source quotes are finite but their sum exceeds the floating-point range.
- Added a regression test with very large finite bid/ask values to assert the derived midpoint remains finite and correct.


## Corrupt live risk-cache restore hardening (PR #86 follow-up)

- Snapshot restoration now refuses to restore when a present live peak is non-finite or non-positive, or when a live day marker is non-finite, non-integral or outside the supported date range.
- A present live day-equity value must be finite and positive before it can replace the durable snapshot value.
- A missing or malformed daily-lock cache is interpreted conservatively as locked; a malformed lock can never be interpreted as an unlocked state during snapshot reconciliation.
- Added source-contract regression tests for corrupt peak/day/equity/lock cache values. Terminal-level fault injection and restart testing remain outstanding.
