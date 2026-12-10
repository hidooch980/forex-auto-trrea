# MGX unified architecture

## Objective and boundary

MGX is the single coordination, evidence, research, risk-governance and reporting environment. This change consolidates the 16 previously top-level Python packages from `modules/` into `mgx/<package>/`, updates affected imports and CI paths, and records the existing MT5/MGX data boundaries. The top-level `modules/` directory is intentionally absent in the final tree. No package was discarded: all 16 contain source code and tests. The Risk Manager source is synchronized byte-for-byte with PR #200; this brings forward the already-reviewed source version and does not add new MQL5 trading logic or a broker adapter in this PR.

All modules are local/offline unless explicitly stated otherwise. The MT5 terminal is the only runtime for the EA. MGX Python tools are operator-invoked local processes; the Control Center is a local application surface. GitHub Actions provides source tests only.

## Unified data flow

```mermaid
flowchart LR
  subgraph MT5["Local MetaTrader 5 terminal"]
    EA["MGX_Risk_Manager EA"]
    LC["MGX_Order_Lifecycle.mqh"]
    COL["TITAN FX Collector"]
    OHLC["Closed OHLC Exporter"]
    RISK["Risk-state scripts"]
    EA <--> LC
    EA --> AUD["Audit CSV"]
    EA --> DEAL["Deal evidence CSV"]
    EA --> RISKCSV["Common risk-state snapshot"]
    RISK --> RISKCSV
    COL --> QUOTE["MQL5/Files/MGX/market_data/quotes.csv"]
    OHLC --> BARS["MQL5/Files/MGX/market_data/closed_ohlc_v2.csv"]
  end
  subgraph LOCAL["Operator-controlled local MGX environment"]
    QING["mgx/import_mt5_quotes.py"]
    MING["mgx/market_data_ingest.py"]
    OING["mgx/mt5_ohlc_ingest.py"]
    JOURNAL["Phase 3 journal / MGX evidence store"]
    CORE["mgx/orchestrator.py: single in-process MGXCore"]
    MGX["MGX internal capabilities: GFIMAC, MIEDS, research, OMNIBRAIN, risk gates"]
    REPORT["Research, risk and audit reports"]
    CC["apps/control_center: local FastAPI/UI"]
  end
  QUOTE --> QING --> MING --> JOURNAL
  BARS --> OING --> JOURNAL
  JOURNAL --> CORE
  CORE --> MGX
  MGX --> CORE
  CORE --> REPORT
  CORE --> CC
  JOURNAL --> CC
  AUD -. "manual review only; no Python importer found" .-> REPORT
  DEAL -. "no Python importer found" .-> REPORT
  RISKCSV -. "no Python importer found" .-> REPORT
  LC -. "MQL5 CSV only; Python JSONL model is separate" .-> REPORT
```

The dashed arrows are documentation of unintegrated evidence, **not implemented data adapters**. The quote and OHLC flows are local file imports; they are not a live feed or background daemon. The Phase 2 bridge accepts typed Python service results and is not an MT5 CSV reader.

## Execution paths and safety

- **No component in this architecture is authorized to submit broker orders.** The MGX Python modules, collectors, exporter, importers, schemas, bundle builder, and Control Center have no broker order-submission route.
- The EA source contains dormant guarded trading code and the standard `CTrade` dependency, but its compile-time execution flag and both new-entry input gates are false. This is a locked source build, not proof that no dormant code exists.
- Account validation remains `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` only.
- Research BUY/SELL output is not an execution permit. Human review remains mandatory.
- No new execution adapter, scheduler, external feed, API, database service, or network egress is introduced.
- GitHub Actions permissions remain `contents: read`; Actions are SHA-pinned.

## Component ownership

- `mgx_system.toml` is the canonical inventory for this logical system boundary: component name, path, language, role, dependencies, tests and gate state.
- `mgx/orchestrator.py` is the only in-process coordination boundary. It invokes registered internal capability bindings, validates evidence packet identity and as-of timestamps, delegates dossier synthesis to `mgx/think_tank.py`, applies conflict/risk-veto gates, and returns research-only state. It has no broker transport, EA command writer, order API, or execution permit.
- The current core is an implemented coordination boundary, not a fully wired runtime: the existing analysis, news, account, portfolio, broker and scanner packages still need explicit typed capability adapters registered with it.
- `mgx/contracts/` describes the observed file formats. It does not modify MQL5 serialization.
- `mgx/mt5_ohlc_ingest.py` is the canonical closed-OHLC parser. `mgx/market_data_ingest.py` is the quote CSV importer. No duplicate parser is introduced.
- `mgx/order_lifecycle.py` remains a separate offline Python JSONL reference model. It is not described as an adapter for the EA's MQL5 CSV.
- Existing `requirements*.txt` files remain in place. `pyproject.toml` adds optional dependency groups; it does not replace the hash-locked CI requirements.

## Dependency inventory findings

Observed requirements files at the PR #200 source head:

| File | Declared constraints | Finding |
|---|---|---|
| `requirements-ci.txt` | Exact pins with SHA-256 hashes, including FastAPI 0.165.2, Pydantic 2.14.4, pandas 3.1.2, NumPy 2.4.6, pytest 9.2.0 | CI lock; must remain byte-for-byte unchanged. |
| `apps/control_center/requirements.txt` | FastAPI >=0.110, uvicorn[standard] >=0.27, Pydantic >=2.0, pandas >=2.0, NumPy >=1.24 | Lower bounds are compatible with the observed CI pins; uvicorn is not in the CI lock. |
| `mgx/ensemble_ai/requirements.txt` | NumPy >=1.26, pandas >=2.1, scikit-learn >=1.4, xgboost >=2.0, TensorFlow >=2.15, joblib >=1.3, Pydantic >=2.6, pytest >=8.0 | Lower bounds for NumPy/pandas/Pydantic/pytest are compatible with the CI pins. scikit-learn, xgboost, TensorFlow and joblib are module extras absent from the CI lock. |

No root `requirements.txt`, root `desktop/requirements.txt`, or `desktop/pyproject.toml` was found at this source head. The actual desktop manifest is `apps/control_center/desktop/requirements.txt` and is listed below. No exact-version conflict was observed among the four retained requirements files. Missing optional extras in the CI lock are a coverage/dependency-installation gap, not a version conflict.

## G2 — Windows MetaEditor operator procedure

From the repository root on the owner's Windows machine:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\mt5\scripts\compile_local.ps1 -MetaEditorPath "C:\Program Files\MetaTrader 5\metaeditor64.exe"
```

The script compiles the four configured sources (Risk Manager EA, TITAN collector, risk-state initializer, drawdown-lock reset) into uniquely named EX5 files under `dist`, writes a MetaEditor log and BUILD_MANIFEST per source, checks the process exit code and exact zero-error summary, and records the source/EX5 SHA-256. It stages the EA with `MGX_Order_Lifecycle.mqh` and records that include's SHA-256.

**G2 is NOT RUN until the owner supplies the four EX5 files, four complete MetaEditor logs, four manifests, MetaEditor/Windows versions, source commit and hashes, zero-error counts, and reviewed warnings.** GitHub Python/source CI and PowerShell parsing do not constitute G2.

## Scope of this PR

This is the single Draft consolidation PR stacked on PR #200. All 16 former top-level module packages have been consolidated under `mgx/<package>/`; the top-level `modules/` directory is removed. It synchronizes `mt5/Experts/MGX_Risk_Manager.mq5` byte-for-byte with the current PR #200 source (no new MQL5 logic), adds the Python single-core coordinator and tests, adds no new runtime order path, does not merge any PR, and leaves the demo score at 2.5/7 (35.7%). The EA/MT5 CSV and Python/MGX relationships that are not connected are explicitly listed rather than simulated.

## Consolidation of former top-level modules

The 16 former packages now live under `mgx/<package>/`: `agent_contracts`, `analytics`, `broker_directory`, `cognitive_cells`, `data_pipeline`, `ensemble_ai`, `erp_api`, `ftmo_compliance`, `market_data_quality`, `news_ai`, `performance_memory`, `portfolio_risk_guard`, `risk_behavior_guard`, `risk_state_store`, `smart_exit`, and `xauusd_phantom`. Their source, test, config, model and local requirements files were moved with blob-identical contents. Cross-package imports in the ERP facade and tests were changed from `modules.*` to `mgx.*`; CI test working directories and paths were updated. No module was deleted because every package contains source code and a test suite (the ensemble AI test scope is guard-only and does not prove model training/runtime readiness).

## Python dependency inventory and compatibility

The source requirements files are retained and are inventoried in mgx_system.toml:

| Source | Declared constraints | Notes |
|---|---|---|
| requirements-ci.txt | Exact pinned packages with SHA-256 hashes (Linux x86_64, CPython 3.11) | CI lock; unchanged. |
| apps/control_center/requirements.txt | FastAPI, Uvicorn, Pydantic, pandas, NumPy minimums | Control Center runtime. |
| apps/control_center/desktop/requirements.txt | Same five packages plus pywebview>=5.0 | Desktop wrapper. |
| mgx/ensemble_ai/requirements.txt | NumPy, pandas, scikit-learn, XGBoost, TensorFlow, joblib, Pydantic, pytest minimums | Optional model package; not in CI lock. |

The root pyproject.toml exposes optional groups: core, control_center, desktop, dev, and ensemble_ai. No mutually exclusive version bounds were found in the declared ranges. Control Center and desktop intentionally share their five base dependencies; desktop adds pywebview. Ensemble lower bounds (NumPy >=1.26, pandas >=2.1, Pydantic >=2.6) are stricter than Control Center minimums, but not contradictory. The CI lock pins newer concrete versions for overlapping libraries (NumPy 2.4.6, pandas 3.1.2, Pydantic 2.14.4, FastAPI 0.165.2, pytest 9.2.0), but omits desktop-only pywebview and the ensemble model stack; a green CI run therefore does not mean every optional runtime has been installed or exercised.

## Owner-approved target: engines and agents are consumed through MGX

The EA must use the analytical engines, specialist agents, research capabilities and councils that belong to MGX. It must **not** load, call, or coordinate those capabilities as independent EA-side modules.

The required direction is:

```text
MGX internal capabilities
  technical / market structure / fundamental / news / sentiment
  scanners / strategy research / specialist agents / councils
  risk / prop rules / compliance / portfolio / account context
                  |
                  v
       MGX CENTRAL ORCHESTRATOR
       - shared market/account context
       - provenance and data-quality checks
       - aggregates capability proposals
       - resolves conflicts and WAIT / NO-TRADE
       - applies independent risk/compliance vetoes
       - records owner approval and decision evidence
                  |
                  v
       one canonical MGX decision + command
                  |
                  v
       MGX MT5 EA adapter
       - validates command/account/expiry/replay state
       - enforces local safety limits
       - executes only an authorized command
       - returns execution evidence and outcomes
                  |
                  +------> MGX reconciliation and lifecycle
```

### Ownership rules

- All engines and agents are internal MGX capabilities. They produce typed analysis, evidence, proposals, confidence/quality metadata, or vetoes; they do not place orders or independently authorize trading.
- The MGX central orchestrator is the only component that aggregates these outputs and owns the final decision state.
- The EA consumes only the canonical MGX command. It does not consume raw agent messages, choose an engine, select a strategy, derive a signal, or invent fallback parameters.
- The EA may reject a command for local safety, malformed/stale/replayed/wrong-account state, but may not relax MGX risk limits or override a veto.
- All EA execution results, rejections, retcodes, fills, deals, positions and reconciliation evidence return to MGX.
- If MGX or its decision service is unavailable, no new entry is permitted. No independent EA mode is allowed.

### Current implementation status

This is the owner-approved target architecture. The Python-side single-core coordinator now exists. Initial typed adapters register the existing closed-bar quality validator and contextual news analyzer through the same MGX core, using an explicit operator-supplied, provenance-bearing `MarketResearchContext`. They do not fetch external data, create trade signals, or authorize orders. The default two-capability set is intentionally insufficient for the three-packet minimum, so it remains fail-closed until further existing MGX capabilities (especially independent risk/compliance and account context) are wired and validated. Technical/fundamental/scanner/broker/portfolio/prop-rule and remaining specialist capabilities are not all integrated yet. The EA still contains dormant local signal/entry/position-management implementations; it has not yet been converted to a command-only adapter. The authenticated MGX-to-EA command channel and EA-to-MGX evidence reconciliation are not implemented or proven. Existing execution locks remain closed.

## Current single-core capability wiring — 2026-12-10

The default build_mgx_capabilities() registry now contains six subordinate bindings, all run by the same in-process MGXCore:

| Capability | Department | Existing package | Output boundary |
|---|---|---|---|
| market_data_quality | D03 | mgx.market_data_quality | Closed-bar data quality evidence |
| market_structure_research | D01 | mgx.market_structure | Confirmed pivots, OB and trendline candidates |
| technical_indicator_research | D06 | mgx.technical_indicators | ATR, RSI, Fibonacci and cumulative-window VWAP descriptors |
| news_context | D07 | mgx.news_ai | Contextual news evidence; never a standalone trade signal |
| portfolio_risk_veto | D10 | mgx.portfolio_risk_guard | Independent portfolio veto evidence |
| behavior_risk_veto | D12 | mgx.risk_behavior_guard | Independent account/behavior veto evidence |

Technical adapters consume the same provenance-bearing MarketResearchContext closed-bar snapshot used by the market-quality capability. Market-structure and indicator outputs are descriptive only. Confirmed-pivot right-window rules are retained; insufficient technical history, invalid bars or missing provenance cause capability failure and central fail-closed handling. No synthetic price input or external market feed is introduced.

CI on code head d67816ffe12a3adb024a2b37e32703a94e161b0e passed all four PR workflows: Python checks, MGX Registry Tests, MGX Broker Intelligence Tests and MGX MT5 EA Source Validation. This includes six-capability dossier and veto-precedence tests. CI does not establish MetaEditor G2, runtime deployment, live market access, profitability, or EA command integration.

Still not registered in the canonical core: broader macro/fundamental research, full economic-calendar intelligence, opportunity scanning/MIEDS, broker and prop-rule verification adapters, wider agent/council evidence, memory/learning feedback, and the authenticated MGX↔EA command/evidence protocol. The six current capabilities are an incremental integration milestone, not completion of the full architecture.

## Macro/fundamental capability integration — 2026-12-10

The canonical `build_mgx_capabilities()` registry now includes `macro_fundamental_context` (D05), executed only by the existing `MGXCore`. Its immutable `FundamentalResearchContext` accepts operator-supplied local observations with source ID, dataset ID, event identity, currency, importance, publication/event timestamps, and explicitly supplied actual/forecast/previous values. It rejects missing provenance, invalid or timezone-naive timestamps, stale/future publication timestamps, invalid numeric values (including booleans), and observations with no reported values. It does not impute values, fetch a live economic calendar, infer a forecast, issue a directional stance, or authorize execution. Its evidence packet is always `NO_VIEW` and explicitly labels macro context as non-signal evidence.

Test-only macro fixtures are synthetic and are not market data. The central registry now has seven capabilities; the integrated dossier test requires D05 and seven evidence packets. The existing `mgx/economic_calendar.py` remains the canonical offline CSV calendar and event-window engine; this adapter does not replace or duplicate that parser. A separate MGXCore adapter for that existing event-risk engine remains a follow-up integration item. No EA, broker, network or order path was changed.


### Validation evidence for the macro capability

The Python checks workflow completed successfully on code commit `ff413f8d75b57935ef1ea14a29d0dce05cc3b542` (run `48528668887`). Its dedicated `MGX mgx/tests pytest compatibility run` step also completed successfully, exercising the new fundamental adapter tests and updated seven-capability integration tests. This is Python CI evidence only; it does not establish MetaEditor G2, runtime deployment, live economic data, or EA integration. The later commits in this PR after that code SHA are documentation/inventory-only.


### Offline economic calendar integration into D05 — 2026-12-10

The existing `mgx/economic_calendar.py` parser and event-risk evaluator are now consumed by the existing `macro_fundamental_context` D05 capability through the typed `EconomicCalendarResearchContext` on `ResearchRequest`. This intentionally reuses the same D05 packet and the same MGXCore; it does not create a second capability owner, duplicate department, independent event engine, or parallel coordinator. The adapter checks the manually reviewed exact source-ID/host allowlist, evaluates only the imported calendar at the request's explicit as-of time and requested currencies, and appends the calendar hash, source IDs, event-risk report digest, and disposition to D05 evidence. Any disposition other than `NO_ACTIVE_EVENT_WINDOW` marks the D05 evidence quality as FAIL; the central core consequently returns `NO_TRADE`. Medium-impact caution is conservatively fail-closed in this initial integration. Calendar provenance remains `UNVERIFIED_IMPORT`; allowlist matching is governance validation, not publisher authentication. No network feed, scheduler, broker adapter, EA transport, or order path is added. Test calendar values and publisher domains are synthetic fixtures only.


### D05 economic-calendar adapter validation — 2026-12-10

The D05 integration test suite now exercises the event-calendar boundary through the same MGXCore, not only the calendar parser in isolation. Synthetic fixtures verify: high-impact windows block; medium-impact caution is also fail-closed under the current conservative policy; stale calendar imports block; stale scheduled-event observations block; cancelled events do not create an event-window veto; currency filtering excludes unrelated events; and a fresh calendar with no active window preserves D05 quality PASS. Every path remains NO_VIEW context evidence and execution_allowed=false; no command or order is produced.

Validation: Python checks run 48533849189 completed successfully on commit 4d0dcdd87b55f025e8639a76a28a5d5def47cfb7. The workflow's full Python test sequence passed, including the dedicated economic-calendar and event-risk tests, broker/governance tests, full mgx/tests pytest compatibility run, risk, account, agent, analytics, FTMO, news, broker-directory, and Control Center suites. This does not authenticate imported publishers or establish live calendar coverage, MetaEditor compilation, MT5 runtime, profitability, or production readiness.


### MIEDS placement and safe integration boundary — 2026-12-10

MIEDS is a cross-functional opportunity discovery/scanning workflow, not a thirteenth department and not an independent decision core. It must not be registered as a fabricated Dxx department (for example D01 or D02) merely to fit the current EvidencePacket department contract.

Current source evidence:
- `mgx/mieds.py::scan_opportunities` is a deterministic scanner over analyst/domain-produced `Opportunity` records. It requires explicit trigger confirmations, source-health state, surveillance state, and session context; account-risk and prop gates are either already verified or explicitly deferred for the downstream Account Survival gate. It emits research dispositions such as WAIT, REJECTED, NO_TRADE and CANDIDATE_FOR_HUMAN_REVIEW; it does not create prices or execution commands.
- `mgx/technical_research_pipeline.py` obtains persisted GFIMAC evidence, replays technical hypotheses, and requires an analyst-authored MIEDS draft, explicit counter-evidence review, reviewer attribution, session definitions and trigger confirmation before assembly. Its later account/ranking path is persistence-backed and must not be silently invoked by the pure `MGXCore.run_research` method.
- `MGXCore` currently owns the canonical EvidencePacket registry and central dossier synthesis. Its registered capability outputs are context/evidence only; the core always returns `execution_allowed=false` and `command=null`.

Integration decision:
1. Keep MIEDS inside the one MGX system, with no new department, service, process, or coordinator.
2. Integrate the pure MIEDS scan as a centrally orchestrated post-evidence stage of the existing MGXCore, not as a fabricated department packet. The stage must consume an immutable, provenance-bearing, point-in-time candidate/context snapshot already validated by upstream capabilities.
3. Keep analyst assembly, counter-evidence attestation, account survival, and persisted ranking as explicit gated transitions. They must not be auto-inferred from a scanner candidate or from a caller-supplied reviewer label.
4. Any missing/stale source-health, surveillance, session, trigger, account/prop rule or candidate evidence must produce WAIT/NO_TRADE (or a hard rejection where the existing contract specifies it). Conflicting evidence or risk veto has precedence over a candidate ranking.
5. The scanner's BUY/SELL direction, score, entry map and candidate rank are descriptive research fields only. They are never a command, authorization, or permission to bypass human review.
6. Before code wiring, define a typed `MiedsResearchContext` and a typed scan result in the existing orchestrator contract; prove deterministic replay, stale/missing context fail-closed behavior, conflict/veto precedence and zero persistence side effects in `run_research`. Then add the stage to the same MGXCore and its canonical tests.

Status: architecture decision recorded; the MIEDS scan is not yet wired into `build_mgx_capabilities()` or `MGXCore.run_research`. This is intentional pending the typed context/result contract above. No new department, independent core, data feed, persistence side effect, EA transport, broker adapter, or order path was added.


### MIEDS central post-evidence stage — 2026-12-10

The existing MGXCore.run_research now accepts an immutable MiedsResearchContext and invokes the existing pure mgx.mieds.scan_opportunities function as a post-evidence stage. This is not a new capability department, process, service, coordinator, or execution adapter. The context carries an explicit context/source/dataset identity, a point-in-time UTC timestamp, analyst/domain-authored Opportunity records, trigger confirmations, source-health states, surveillance states, session states, material-conflict IDs, and a freshness ceiling. Mutable mappings are not accepted: gate inputs are immutable tuples of key/value pairs and duplicate keys are rejected.

The stage validates context identity and timestamp against the parent research request, restricts candidates to the requested instrument, requires complete surveillance and session snapshots, validates nonempty typed supporting evidence/source identities, enforces UTC evidence timestamps and evidence freshness, and delegates source-health, trigger, expiry, account/prop gate, and conflict checks to the existing scanner. Missing/stale/invalid inputs fail closed to NO_TRADE or WAIT; scanner rejections and expired setups cannot be elevated by a candidate score. Existing MGX dossier risk vetoes and evidence conflicts retain precedence over any MIEDS candidate. Context/source/dataset identifiers and source-health states are still operator-supplied attestations; this stage does not cryptographically authenticate the publisher or prove an external source's real-world health.

A candidate is surfaced only as CANDIDATE_FOR_HUMAN_REVIEW; its direction, score and entry map remain descriptive research fields. The typed result has execution_allowed=false and command=null. The scanner path is pure and does not call the persistence-backed technical assembly, account-survival, ranking, journal, EA transport, or broker order paths. The MIEDS context is optional for generic research requests; a caller that marks it required receives fail-closed NO_TRADE when it is absent.

Validation on code commit 9e58a78e7b4ed2fd7263935bdde1f19fad9daf32: Python checks run 48536989527 completed successfully; PR checks 48536999533 (Python), 48536999387 (registry), 48536999461 (broker intelligence), and 48536999401 (MT5 EA source validation) also completed successfully. The full mgx/tests pytest compatibility suite reported 1169 passed and 98 subtests passed; Control Center reported 69 passed. The new MGXCore MIEDS tests cover deterministic replay, candidate-only human review, missing required context, as-of mismatch, missing/stale supporting evidence, missing source health, missing trigger, surveillance gate, material conflict, incomplete session snapshot, and risk-veto precedence. This is Python CI evidence only; it does not establish MetaEditor compilation, MT5 runtime, live feed coverage, broker connectivity, trading performance, or production readiness.

No EA logic, execution flags, account-mode restriction, PR base, or merge state was changed.


### GFIMAC-to-MIEDS evidence binding hardening — 2026-12-10

The central MIEDS stage now requires a typed GFIMAC FusionResult in addition to the snapshot manifest. The supplied fusion result must have the same evidence hash as the context, an acceptable VALID or VALID_WITH_WARNINGS status, no rejected records or unresolved conflicts, and a well-formed unique accepted-record manifest. Every MIEDS snapshot record ID must be included in the GFIMAC accepted-record set. The source-revision manifest must cover the evidence source IDs, and the source-health manifest may not contain unrelated sources. These checks are fail-closed and do not grant trading authority.

Additional tests cover missing typed fusion result, hash mismatch, unacceptable fusion status, and a MIEDS snapshot record absent from the accepted GFIMAC set. The GFIMAC FusionResult is still a caller-supplied typed attestation: the central stage does not independently reconstruct or cryptographically authenticate the underlying DataRecord batch, source registry, or publisher. A future trusted intake boundary must produce the FusionResult and snapshot manifest from the same immutable persisted batch before this can be treated as independently verified source provenance.

Latest validated code/test head: bb1c077e5a0205e05bef45ad480fa5acb614c157. The first run exposed three test failures: the GFIMAC FusionResult was not forwarded by the persisted technical adapter, and two fail-closed tests had reversed expected reasons. The adapter now passes snapshot.fusion into the single MGXCore context, and the assertions were corrected. On the final code/test head, Python checks run 48554810653 completed successfully: 1182 MGX tests passed, 98 subtests passed, and Control Center reported 69 passed. Pull-request Python checks run 48554816707 also completed successfully. Registry run 48554816362, Broker Intelligence run 48554816378, and MT5 EA source validation run 48554816573 all completed successfully. These are source/Python/CI checks only; MetaEditor compilation, MT5 runtime, Strategy Tester, and broker demo remain untested.
