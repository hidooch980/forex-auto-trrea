# MGX — One EA, Four Account Profiles

**Status:** offline model + source-level MT5 account-mode detection only. This document does not authorize orders.

## Architecture

There is one EA core: `mt5/Experts/MGX_Risk_Manager.mq5`. Account differences are policy/profile metadata above strategy logic; no profile-specific EA copies or broker execution adapters are introduced. The EA continues to require `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING`.

The Python model retains legacy `AccountType.REAL` and `AccountType.PROP` behavior when no new `profile_id` is assigned. New profiles are explicit and fail closed. A profile assessment is not an order permission. For DEMO, `status=VALIDATION_ONLY` and `validation_eligible=true` mean only that the offline evidence is sufficient to enter the validation process; they do not enable the EA, permit an order, or satisfy G2–G6. `execution_allowed` remains false unconditionally for every new profile in this stage.

## Profile catalogue

| Profile ID | Account type and MT5 trade mode | Phase | Rule source | Default state | Review required |
|---|---|---|---|---|---|
| `DEMO` | `AccountType.DEMO`; MT5 must report `ACCOUNT_TRADE_MODE_DEMO` | `none` | MGX demo baseline only | **VALIDATION_ONLY** with exact account/mode-matched terminal evidence (`validation_eligible=true`); otherwise `INSUFFICIENT_DATA` | Eligibility means validation workflow only, not EA enablement or order permission. Preserve hedging restriction and pass G2–G6 independently. `execution_allowed=false` always. |
| `PROP_CHALLENGE` | `AccountType.PROP`; MT5 mode must be explicitly declared per account as DEMO, CONTEST or REAL. A simulated prop account may appear as DEMO/CONTEST. | `challenge` or `verification` | Exact versioned company/product/phase `PropRuleSet` | **BLOCKED**; missing/mismatched phase rules = `RULE_UNVERIFIED` | Official current agreement, product and phase reviewed; separate owner decision after demo gates. |
| `PROP_FUNDED` | `AccountType.PROP`; MT5 mode must be explicitly declared per account as DEMO, CONTEST or REAL. A funded simulated prop account remains PROP, not PERSONAL_REAL. | `funded` | Separate versioned funded-phase `PropRuleSet` | **BLOCKED**; funded rules missing or challenge rules reused = `RULE_UNVERIFIED` | Funded agreement and payout/risk terms reviewed independently; G0–G6 and separate owner decision. |
| `PERSONAL_REAL` | `AccountType.REAL`; MT5 must report `ACCOUNT_TRADE_MODE_REAL` | `none` | Owner-approved, account-specific `AccountLimitPolicy` | **BLOCKED** without policy; remains blocked in this stage | Owner supplies and approves actual account risk limits; G0–G6 and separate owner decision. |

For PROP profiles, the expected MT5 mode is stored explicitly in the account profile. The observed mode must match it exactly. A REAL MT5 trade mode does not turn a PROP account into a personal brokerage account.

## Non-transferable rule boundaries

- `PROP_CHALLENGE` rules are phase-bound. Challenge rules are not a fallback for `PROP_FUNDED`.
- The example percentages, targets, consistency values and minimum days in `modules/ftmo_compliance/ftmo_compliance.py` are examples for that module's named FTMO products only. They are not universal prop rules and are not imported as verified defaults.
- If the exact company, product, phase, current agreement, rule version or reviewer evidence is absent, status is `RULE_UNVERIFIED`; no new risk is permitted.
- `PERSONAL_REAL` requires an owner policy pinned to that account. No risk percentages are guessed or copied from prop rules.
- A funded simulated prop account remains a PROP profile regardless of whether its terminal mode looks simulated or uses a real-trade enum.

## Demo baseline — preserved, not generalized

The EA source defaults remain unchanged:
- Risk per trade: **0.25%**
- Daily loss: **1.0%**
- Equity drawdown: **5.0%**
- Aggregate open risk: **1.5%**
- Maximum positions: **3**
- Maximum trades per day: **3**

These are the existing MGX EA demo baseline values, not verified limits for any prop firm or personal account. No strategy signal, sizing formula or risk input is changed by the profile work.

## MT5 detection and fail-closed behavior

- Input `InpAccountProfile` defaults to `DEMO`.
- The offline DEMO assessment requires a typed, account- and mode-matched `TerminalAccountEvidence`; absent or mismatched evidence returns `INSUFFICIENT_DATA`.
- On initialization, the single EA reads `ACCOUNT_TRADE_MODE`, checks the API error and accepts only known DEMO/CONTEST/REAL enum values.
- Unknown/unreadable mode blocks the profile. DEMO selected on a non-DEMO account blocks entries. Any of the three non-DEMO profiles blocks entries in this stage, even when the observed mode is otherwise valid.
- A profile-mode mismatch is logged. The existing retail-hedging-only check remains in force.
- The profile guard is checked in runtime initialization, the tick path, the chart toggle path and the final pre-send permission recheck.

## Broker/prop-firm identity and rule-update lifecycle

- The EA now reads `ACCOUNT_COMPANY` and `ACCOUNT_SERVER` locally and logs them as **broker metadata only**. It does not claim that either string is the prop-firm brand, product, or account phase.
- The offline `mgx/prop_firm_identity.py` resolver accepts only exact company/server aliases in an owner-reviewed `PropFirmAliasRecord`. Matching is case/whitespace normalized only; no fuzzy match, guessed brand, or automatic account-phase inference is allowed.
- If no exact reviewed alias exists, identity is `BROKER_METADATA_ONLY`; if aliases point to multiple firms, identity is `AMBIGUOUS`. Both states block rule association.
- An alias record must carry owner reviewer, review timestamp, evidence reference, and official domains. A matched alias is still operator/owner-reviewed metadata, not cryptographic proof from the terminal.
- Rule snapshots are imported evidence records, scoped to exact firm, product, phase, version, official HTTPS domain, effective date, and SHA-256 content hash.
- The offline updater compares imported candidate snapshots with the pinned snapshot. A changed version or content hash yields `UPDATE_DETECTED`; the candidate remains pending owner review. Wrong firm/product/phase or an unapproved host yields `RULE_UNVERIFIED`.
- **No candidate is auto-activated.** `activate_candidate=false` and `execution_allowed=false` for every result. The previous pinned rules are not silently replaced.
- This GitHub-only stage does not crawl websites, poll public pages, use external APIs, or send account metadata outside MT5. Therefore it detects changes only after an official document snapshot has been imported. Automatic remote checking requires a separately approved source-access design and is not claimed as implemented.
- Broker metadata does not determine whether an account is a prop challenge, verification, or funded account. Product and phase must remain explicitly supplied and reviewed.

## Immutable safety locks for this stage

```text
MGX_EXECUTION_BUILD_ENABLED=false
InpStartEnabled=false
InpAllowNewEntries=false
execution_allowed=false
```

No order, demo or live, is sent. No broker adapter, live feed, paid API, VPS, external account-data transfer or new strategy engine is added.

## Acceptance and deferred work

Source-level Python and MQL5 contract tests can validate the offline model and guard wiring only. The Python model has behavioral coverage for DEMO evidence acceptance/rejection and the `VALIDATION_ONLY`/eligible/not-executable distinction. The MQL5 tests are source-contract/text checks, not an execution of EA logic. They do not prove MetaEditor compilation, terminal account detection, Strategy Tester behavior or broker-demo behavior; actual EA behavior awaits G2 and later G4.

Still required: Windows MetaEditor compile; Strategy Tester; supervised demo-only forward test and order/deal reconciliation; independent risk/security review. The demo score remains the tracker value and does not increase because of source or Python tests.
