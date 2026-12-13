# Sarmayegozar Bartar (SGB) prop rules in MGX

Status: **offline rule model + stricter-only EA overlay. Not an SGB integration.** Execution stays locked (`MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, hedging-only `INIT_FAILED`). Selecting an SGB rule set never unblocks the `PROP_CHALLENGE` / `PROP_FUNDED` / `PERSONAL_REAL` profiles.

## Sources (read 2026-12-13 18:37 UTC)

SGB states that only the written rules on its website are authoritative (support or AI-chat answers can be wrong). Re-check these pages before relying on any number:

- General rules: https://sarmayegozarebartar.com/select-the-rules/
- Plan A rules: https://sarmayegozarebartar.com/rulesca/
- Plan B rules: https://sarmayegozarebartar.com/rulescb/
- FAQ: https://sarmayegozarebartar.com/faq/
- Plan pages: https://sarmayegozarebartar.com/plan-a/ and https://sarmayegozarebartar.com/plan-b/

SHA-256 of the extracted page text is stored in `mgx/prop_firm_sgb_rules.py` (`SOURCE_TEXT_SHA256`).

## Critical finding: automated EAs are NOT allowed

Plan A and Plan B rules ("آیا استفاده از اکسپرت و ربات مجاز است؟"): **"استفاده از اکسپرت های معامله گر خودکار مجاز نمیباشد"** (automated-trading expert advisors are not permitted). Money-management EAs (e.g. Trading Board, Glory) are permitted; copy-trade EAs are permitted with conditions. The FAQ repeats it: "استفاده از اکسپرت‌ها و ربات‌هایی که به‌صورت خودکار معاملات را باز یا بسته می‌کنند، مجاز نیست."

Consequence in MGX: with any SGB rule set the EA is a **risk monitor / money-management display only**. `MGXSgbBlocksEntries()` always returns true (audit `SGB_AUTOMATED_ENTRY_PROHIBITED`), independent of the build lock. A future execution build must not change this without a written SGB confirmation (ask SGB support by ticket).

## Device, IP, VPS and multi-account rules

Found on /rulesca/ and /rulescb/ (same wording on both):

- "استفاده مشترک از حساب‌ها، واگذاری یا فروش حساب، اشتراک‌گذاری اطلاعات ورود، ورود به چند حساب کاربری متعلق به هویت‌های جداگانه از طریق آی‌پی یا دستگاه یکسان ( شامل سایت، متاتریدر و پنل آنالیز ) تحت هیچ شرایطی مطلقا مجاز نمیباشد" (shared accounts, selling accounts, sharing logins, or logging in to accounts of different identities from the same IP or device, including the site, MetaTrader and the analysis panel, is never allowed).
- "اشتراک ای پی و اشتراک های لاگین و دستگاه بین هویت ها و ایمیل های مختلف ... مطلقا مجاز نمیباشد"; these violations are checked at payout request.
- One user account per person; multiple user accounts with different identities or emails are forbidden.
- **VPS:** "استفاده از سرورهای خصوصی مجازی (VPS) برای انجام معامله غیر مجاز میباشد." FAQ: "استفاده از VPS برای ورود و انجام معاملات در حساب‌های سرمایه‌گذار برتر مجاز نیست."
- Max 2 simultaneously active accounts and USD 250,000 total active plans per person.
- Copy trading between different traders is forbidden; between your own accounts it is allowed.

### Device ID in the EA

MQL5 has **no hardware-ID API**. The dashboard's "Device ID" is the first 12 hex characters of SHA-256 over `TERMINAL_DATA_PATH|TERMINAL_COMMONDATA_PATH|TERMINAL_COMPANY`: a stable, non-secret identifier of this **MT5 installation**, not of the computer or IP. It is written once per init to the audit CSV as `DEVICE_ID` (login, server, id). Optional `InpExpectedDeviceId` (empty = off): a mismatch keeps new entries blocked and audits `DEVICE_ID_MISMATCH`. It cannot prove SGB device/IP compliance; it only shows the EA is running on an unexpected installation.

## Rules and how the EA enforces them

| Rule (official) | Value | EA (stricter-only) |
|---|---|---|
| Daily drawdown | 5% of balance at broker-server 00:00; balance and equity must not cross; a touch is a violation even with slippage or recovery | Day-start balance rebuilt from deal history since server 00:00. Buffer `InpSgbDailyStopPercent=4.0`: `SGB_DAILY_BUFFER_HIT` + PAUSED=1. Hard touch audited `SGB_DAILY_HARD_LIMIT_TOUCHED` |
| Max drawdown | 12% of initial balance, static | `InpPropInitialBalance`; buffer `InpSgbTotalStopPercent=10.0`: `SGB_TOTAL_BUFFER_HIT` + PAUSED=1; `SGB_TOTAL_HARD_LIMIT_TOUCHED` |
| Open risk (single or simultaneous trades) | Equity may not fall more than 3% (1k-50k) or 2% (100k/200k) below the **current** balance; slippage overshoot tolerated, intentional (no SL) is a violation | Cap 2.5% / 1.7%: `SGB_OPEN_RISK_CAP_HIT`, entries blocked while exceeded |
| 50k/100k/200k only | Misuse (account rolling, multiple accounts for gambling) can lead SGB to cut risk to 1% or leverage to 1:10 | `InpSgbAbusePenaltyActive` lowers the hard limit to 1% and the cap to `InpSgbOpenRiskCapPenaltyPercent=0.8` (50k+ only) |
| Targets | Plan A 8% / 4%; Plan B 10% / 5%; none on the SGB (simulated-real) account | `SGB_TARGET_REACHED_LOCK` + PAUSED=1 (no new trades until the next phase account is issued) |
| Deadlines | Plan A: phase 1 30, phase 2 60 calendar days from the first trade (one 10-day phase-1 extension on request); Plan B none | `InpSgbPhaseFirstTradeTime`; `SGB_PHASE_DEADLINE_EXPIRED` |
| Minimum trading days | Plan A 5, Plan B 3 per phase | Python model only (needs trade history) |
| Crypto at the weekend | No crypto order activation (pending, TP, SL, buy, sell) while the global market is closed (site example: EURUSD closes 22:00 broker Friday, reopens 22:00 broker Sunday) | `SGB_CRYPTO_WEEKEND_BLOCK` for crypto symbols (SYMBOL_PATH contains "Crypto" or name starts with a hint in `InpSgbCryptoSymbolHints`) |
| Weekend holding | Allowed; Monday gaps can jump stops | `SGB_WEEKEND_HOLD_WARNING` (Friday from `InpSgbFridayWarnHour`; execution is locked, so warning only) |
| Tick scalp | Profitable trades closed in under 30 s may total at most 20% of the phase target (or of the withdrawable profit on the SGB account); checked at phase/reset/payout request; excess means reset | Python model (`tick_scalp_profit_cap`); not enforced in the EA |
| Inactivity | First trade within 30 days of the order; at most 30 days between trades | Documented only |
| Profit split | Plan A 80% for two months, up to 85% from month 3; Plan B 75% first payout, 80% payouts 2-6, 90% from payout 7 | Documented only |

Leverage (all plans): crypto 1:10, oil/brent 1:20, Dow Jones 1:50, other indices, metals and FX 1:100.

## Inputs (group "10 - Prop rules")

`InpPropRuleSet` (NONE default, SGB_PLAN_A, SGB_PLAN_B), `InpSgbPhase`, `InpPropInitialBalance` (0 = N/A, entries blocked), the buffers above, `InpSgbFxCloseHourFriday` / `InpSgbFxOpenHourSunday` (22 / 22), `InpSgbFridayWeekendWarning`, `InpSgbFridayWarnHour`. Buffers above the SGB hard limits, non-finite values or a non-SGB account size return `INIT_PARAMETERS_INCORRECT`.

Presets: `mt5/presets/MGX_SGB_PlanB_10k.set` and `MGX_SGB_PlanA_10k.set` (all locks false).

## Open questions (ask SGB support by ticket)

1. Is a read-only risk-monitor EA (this EA with execution locked) acceptable on SGB accounts? Rules allow money-management EAs; confirm in writing.
2. Exact broker-server time zone and weekend close/open hours used for the crypto rule (site: server is 3:30 behind Tehran; example close 22:00 broker).
3. Whether the open-risk rule is evaluated on floating equity only or also on closed-trade losses within the moment.

## Limits

- Not verified on a live SGB account or chart; the test terminal is offline.
- The day-start balance depends on complete deal history in the terminal; if it is unavailable the daily floor shows N/A and entries stay blocked.
