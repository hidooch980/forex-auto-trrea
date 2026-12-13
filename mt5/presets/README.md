# MGX tester presets

`MGX_G3_tester_riskstate_autoinit.set` (UTF-16 LE, MetaTrader 5 preset format) is for **MT5 Strategy Tester runs only**.

- All execution locks stay off: `InpStartEnabled=false`, `InpAllowNewEntries=false`. `MGX_EXECUTION_BUILD_ENABLED` is a compile-time `false` that no preset can change.
- `InpTesterAutoInitRiskState=true` makes the EA seed a **fresh, tester-isolated** durable risk snapshot (`MGX_TesterRiskState_<login>_<magic>_<scope>.csv` in the Common Files folder, same V3 SHA-256 schema as `MGX_Initialize_Risk_State.mq5`) at `OnInit`, so the durable-state reload succeeds in the tester. Outside a single Strategy Tester run (any chart, or an optimization) the option is refused, audited as `TESTER_RISK_STATE_AUTOINIT_REJECTED` and the EA stays fail-closed.
- Real/demo charts keep using `MGX_RiskState_*` only; tester runs never read or write that namespace.
- Using this preset is **not** a G3 pass. It does not create trades: the EA currently has no EA-local entry path (see `DEMO_FIRST_COMPLETION_TRACKER.md`, "Tester-only durable risk state initialization").
- Copy to `MQL5\Profiles\Tester\` and reference it from the tester `.ini` with `ExpertParameters=MGX_G3_tester_riskstate_autoinit.set`.

## SGB (Sarmayegozar Bartar) overlay presets

`MGX_SGB_PlanB_10k.set` and `MGX_SGB_PlanA_10k.set` (UTF-16 LE) select the SGB rule overlay for a 10,000 account, phase 1, with the default safety buffers (daily 4.0%, total 10.0%, open risk 2.5%). All execution locks stay off and the profile stays DEMO. SGB rules forbid automated-trading EAs, so under these presets the EA only monitors, warns and audits; it never opens trades. See `mt5/docs/PROP_SGB_RULES.md`.
