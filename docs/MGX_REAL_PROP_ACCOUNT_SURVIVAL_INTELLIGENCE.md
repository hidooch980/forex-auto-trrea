# MGX Real & Prop Account Survival Intelligence

## Purpose and precedence

This is an independent account-protection control plane. It sits above signal research,
strategy selection, the entry council and any future broker adapter. A strategy may
propose an order; it cannot override an account guard, drawdown limit, prop rule, margin
constraint, emergency lock or human approval requirement.

The current implementation is a deterministic offline Python core. It does not connect
to a broker, read a live account, send/cancel/modify/close orders, request payouts or
claim that an account is safe in production.

## Components

1. **Real Account Guardian** — requires an account-specific risk policy; missing policy blocks new risk.
2. **Prop Firm Guardian** — requires a version-pinned PropRuleSet; absent, mismatched or not-yet-effective rules block.
3. **Account Digital Twin** — emits balance, equity, floating P&L, daily loss remaining, max drawdown remaining, open risk, free margin, correlation exposure, consecutive losses, compliance, payout status and survival state.
4. **Dynamic Position Sizing** — caps size by user risk budget, account risk %, portfolio remaining risk, daily remaining loss, maximum drawdown remaining, open risk, transaction costs and free margin.
5. **Daily Drawdown Protector** — supports amount/percentage and balance/equity bases, exact timezone and local reset time, and requires a post-reset reference snapshot.
6. **Maximum Drawdown Protector** — supports static and trailing high-watermark modes, amount/percentage limits and balance/equity bases.
7. **Equity & Balance Monitor** — accepts typed snapshots and floating P&L; account data must be fresh and connection health true.
8. **Margin & Leverage Intelligence** — calculates free margin and margin level and blocks at the configured margin-call threshold.
9. **Prop Rules Compliance Engine** — immutable, versioned rulesets with official HTTPS source URL, retrieval/effective timestamps, reviewer attribution and account pinning.
10. **Payout Eligibility Monitor** — reports a candidate only after modeled day/profit/consistency/wait conditions; never guarantees payment.
11. **Multi-Account Risk Manager** — aggregates gross risk and correlation buckets without netting offsetting exposures.
12. **Account Performance Intelligence** — snapshot fields preserve consecutive losses, profit and trading-day inputs for later analytics; a statistical performance/behavior model is not yet implemented.
13. **Emergency Account Protection** — emergency new-order lock is separate from close-review state. Automatic liquidation is hard-disabled.
14. **Trade Permission Gateway** — deterministic idempotent decisions: APPROVED, APPROVED_WITH_LIMITS, WAIT, BLOCKED, RULE_UNVERIFIED, INSUFFICIENT_DATA, EMERGENCY_LOCK.
15. **Account Audit & Reporting** — account twin snapshots append to the local Phase 3 hash-chain journal.

## Calculation contract

- Monetary values are denominated in the account base currency.
- Daily loss uses the rule-defined basis. Equity basis includes floating P&L as represented by the supplied equity; balance basis does not.
- Daily reference timestamp must be at or after the latest reset instant computed with IANA timezone data and the exact local reset time. DST gaps and ambiguous repeated local reset times fail closed rather than guessing an offset.
- Account rules must have been reviewed within the configured freshness window (90 days by default); stale or future-dated rule reviews block.
- Static maximum drawdown anchors to initial account balance. Trailing maximum drawdown anchors to the configured balance/equity high-watermark.
- Percentage limits use the relevant reference/anchor value. Amount limits use the configured absolute amount.
- Open risk is the greater of the account snapshot aggregate and the sum of supplied position stop-risk records, preventing accidental undercount from a partial list.
- Position sizing includes stop-distance loss plus explicit commission, swap, spread, slippage and other transaction costs. Free margin is an independent cap.
- Correlation buckets are gross risk summaries; no diversification credit or netting benefit is assumed.

## Trade Permission Gateway

A permission decision is not an order. Even APPROVED requires human review and a future trusted execution adapter. The gateway itself checks the immutable ruleset ID, firm, timezone/reset, effective date and freshness; it does not trust a caller-supplied boolean for prop-rule verification. Duplicate order IDs are idempotent; reusing an ID with a different payload is blocked. Emergency lock blocks new orders only. No close order is automatically sent.

## Source and trust limitations

- official_source_url must be HTTPS, but the code does not fetch or cryptographically authenticate the firm website. verified_by is reviewer attribution, not proof of identity. An authorized human must independently compare the exact account agreement/rules and record the review.
- Rulesets are immutable by ID. A rule change requires a new version and explicit account repinning, followed by reevaluation of open positions.
- Account snapshots are caller-supplied. No broker adapter, terminal feed, heartbeat, account statement reconciliation or clock synchronization is integrated.
- The Phase 3 journal is local and tamper-evident, not protected against a privileged filesystem owner replacing the database. Protected external checkpoints/backups are still required.
- Payout status is eligibility analysis only and cannot guarantee provider acceptance or payment.
- Current correlation exposure uses caller-provided correlation groups and gross stop-risk sums. A statistically estimated rolling correlation model is not yet connected.
- Consecutive-loss exposure is recorded, but adaptive streak throttling and behavioral performance diagnostics remain future work.

## Acceptance tests

Run: python -m unittest mgx.tests.test_account_survival -v

Coverage includes immutable account/rule registration, timezone and reset validation, DST gap/fold rejection, static/trailing and percentage drawdown, balance/equity basis, missing/stale/future snapshots, stale rule review, connection loss, position sizing, transaction cost components, margin caps, duplicate order idempotency, emergency lock, payout conditions, multi-account aggregation and Phase 3 snapshot persistence.

## Release gates still open

- Independent tests against real broker statement/account data and each official prop agreement.
- DST transition and reset-boundary tests for every supported timezone.
- Floating commission/swap/spread/slippage reconciliation against actual broker statements.
- Concurrency and reconnect tests, duplicate/late/out-of-order account events, and process crash recovery.
- Historical replay, stress scenarios, multi-account portfolio integration and independent risk sign-off.
- Signed identity, authenticated owner approvals, separately authenticated veto role, protected off-device audit backups.
- MetaTrader compile, terminal-connected device tests, demo-account tests and same-build artifact verification.
- Any broker execution adapter requires separate review and explicit owner approval. Live trading remains disabled.


## GFIMAC data dependency

Account Survival may consume broker/account telemetry only after source, timestamp, quality, market/account scope and provenance are validated under [GFIMAC](MGX_GLOBAL_FINANCIAL_INTELLIGENCE_MARKET_AWARENESS_CENTER.md). GFIMAC quality does not itself prove broker connectivity or account identity. Missing, stale, unverified or conflicted critical account inputs remain hard stops. Account-specific rules and the Account Survival gateway retain final authority.


## One EA / four account profiles — 2026-12-09

The four-profile extension is specified in [MGX_ONE_EA_FOUR_ACCOUNT_PROFILES.md](MGX_ONE_EA_FOUR_ACCOUNT_PROFILES.md). The single MT5 EA remains hedging-only. Python now distinguishes DEMO, PROP_CHALLENGE, PROP_FUNDED and PERSONAL_REAL without changing legacy REAL/PROP behavior for profiles that do not opt into the new profile IDs. New profile assessments are offline and never grant execution permission. DEMO is validation-only; all non-DEMO profiles remain blocked in this stage. FTMO example presets are not treated as universal or phase-independent rules.
