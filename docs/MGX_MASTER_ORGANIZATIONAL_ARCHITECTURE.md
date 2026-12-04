> **Canonical architecture notice (2026-12-04):** This document preserves the detailed organizational baseline and historical design decisions. The authoritative end-to-end target is now [MGX TITAN Target Architecture v1](MGX_TITAN_TARGET_ARCHITECTURE_V1.md). Naming hierarchy: **MGX = system; TITAN = master architecture; OMNIBRAIN = central intelligence; D12 = independent oversight**. If an older section conflicts with TITAN v1, TITAN v1 governs. Existing code and capabilities must still be migrated and verified; this notice does not claim full deployment.

# MGX Master Organizational Architecture — v1.0

**Repository:** `hidooch980/forex-auto-trrea`  
**Canonical branch:** `mgx/metatrader-ea-offline-v1`  
**Status:** architecture baseline and deterministic registry; not a staffed organization, deployed agent fleet, licensed exchange, broker, investment adviser or live trading system.

## 1. Purpose and design rule

This document is the single organizational source of truth for MGX. It defines command authority, four core divisions, independent oversight, department ownership, shared services, market halls, asset councils, specialist blueprints, information flow and acceptance gates.

Avoid creating duplicate departments or multiplying agent counts without a distinct mandate. Every unit must have one primary owner, explicit interfaces and prohibited actions. Cross-functional dependencies do not create a second owner.

## 2. Top-level command

1. **Owner / Final Human Authority:** the user. Retains final approval for sensitive, paid, public, irreversible or account-related actions.
2. **ARIAN PRIME / Central Coordinator:** routes tasks, checks dependencies, assembles status and coordinates work. Cannot rewrite specialist findings, approve sensitive actions, change risk limits or override independent veto.
3. **Four core divisions:** Elite Traders, Think Tank, World Intelligence and Capital Command.
4. **Independent Risk & Audit Office:** reports directly to Owner, not to ARIAN PRIME or any division. Has independent stop/veto authority and cannot be overruled by coordinator, division lead, council or synthesis judge.
5. **Department and council layer:** accountable domain ownership and asset-specific research.
6. **Shared services:** common data, provenance, quant, risk, broker intelligence, validation, ledger and security capabilities.

## 3. Four core divisions and unique primary ownership

### 3.1 MGX Elite Traders
**Mandate:** asset research, market structure, technical/quantitative methods and strategy validation.

Primary departments:
- D01 Market Structure & Price Action
- D02 Quantitative Research & Statistics
- D06 Technical Pattern Research
- D08 Crypto & Digital Asset Research
- D11 Strategy Validation & Research Lab

Operating units: Forex Research; Digital Asset Research; Market Structure Lab; Quant Research; Technical Pattern Lab; Strategy Validation Lab.

Deliverables: sourced asset dossiers, point-in-time market-structure reports, statistical robustness reports, reproducible strategy validation.

### 3.2 MGX Think Tank
**Mandate:** challenge, debate, strategic foresight, research methods, red-team review and evidence-linked synthesis.

Operating units: Strategic Foresight Council; Four-Sided Debate Chamber; Research Methods Council; Adversarial Review Office; Synthesis & Decision Quality Office; Asset Council Design Office.

Think Tank is a cross-disciplinary deliberation layer, not a second owner of the 12 departments. It receives department outputs, records disagreement and returns challenge requests. It cannot convert consensus into verified evidence or issue trade approval.

### 3.3 MGX World Intelligence
**Mandate:** source-grounded intelligence about markets, macro, news, data and broker/legal entities.

Primary departments:
- D03 Market Data & Quality
- D05 Macro & Fundamental Research
- D07 World Intelligence & News
- D09 Broker Due Diligence

Operating units: Market Data Intelligence; Macro Intelligence; World Newsroom; Broker & Regulatory Intelligence; Source Verification Desk.

Deliverables: validated data envelopes, dated macro/event briefs, claim-level provenance and evidence-backed broker dossiers. No broker endorsement without exact legal entity and primary-source evidence.

### 3.4 MGX Capital Command
**Mandate:** portfolio-level capital preservation, exposure, liquidity, implementation cost and stress research.

Primary departments:
- D04 Liquidity & Execution Research
- D10 Portfolio & Capital Risk

Operating units: Portfolio Risk Command; Liquidity & Execution Research; Stress & Scenario Lab; Capital Allocation Research; Drawdown & Concentration Monitor.

Deliverables: aggregate hypothetical exposure reports, cost analysis, stress scenarios and no-trade/escalation flags. It cannot autonomously change risk limits or execute orders.

## 4. Independent Risk & Audit Office

D12 Security, Governance & Independent Audit is assigned exclusively to this office. Reporting line is direct to Owner. Veto scope includes research dossiers, council activation, sensitive workflows, release gates and policy bypass. Veto cannot be overridden by ARIAN PRIME, Think Tank, Capital Command or any department.

The office must remain separate from proposer, analyst, council chair, strategy owner and synthesis judge identities. A veto or unresolved critical finding yields BLOCKED, never a majority vote.

## 5. Twelve departments — canonical ownership

| ID | Department | Primary owner |
|---|---|---|
| D01 | Market Structure & Price Action | Elite Traders |
| D02 | Quantitative Research & Statistics | Elite Traders |
| D03 | Market Data & Quality | World Intelligence |
| D04 | Liquidity & Execution Research | Capital Command |
| D05 | Macro & Fundamental Research | World Intelligence |
| D06 | Technical Pattern Research | Elite Traders |
| D07 | World Intelligence & News | World Intelligence |
| D08 | Crypto & Digital Asset Research | Elite Traders |
| D09 | Broker Due Diligence | World Intelligence |
| D10 | Portfolio & Capital Risk | Capital Command |
| D11 | Strategy Validation & Research Lab | Elite Traders |
| D12 | Security, Governance & Independent Audit | Independent Risk & Audit |

Department-level roles and dependency graph remain defined in `mgx/departments.py`. Each department must have a lead, domain researcher, data steward, independent critic and audit reviewer (with D12's independent separation rules). Department readiness is not proof of production deployment.

## 6. Six market halls

H01 Forex; H02 Digital Assets; H03 Equities; H04 Indices; H05 Commodities; H06 Macro & Rates. Halls are research routing boundaries, not trading venues or exchange matching engines. Their department allowlists and required data fields are defined in `mgx/market_halls.py`.

## 7. Asset councils

Every eligible canonical instrument may receive one logical asset council with seven distinct functions:
1. Chair / research owner
2. Fundamental and macro (or protocol/token specialist)
3. Technical and market structure
4. Quantitative/statistical
5. News, event and sentiment verification
6. Liquidity, venue and execution risk
7. Independent critic

Reviewer and veto identities remain outside the council membership. Forex instruments require real provider/broker symbol discovery. Crypto top-100 membership requires a dated, reproducible ranking snapshot and canonical network/contract identity. No permanent hard-coded top-100 list.

## 8. Think Tank debate and specialist roles

Four-sided debate: Bull, Bear, Adversarial Critic, Independent Judge. The judge summarizes; it cannot overrule the independent risk/audit veto. Conflicts may produce CONFLICTED_NO_TRADE or INSUFFICIENT_EVIDENCE.

Existing 16 thought-role blueprints and 16 trusted-assistant blueprints are role specifications, not running AI instances. Existing 16-role financial advisory council is also research-only; it does not imply licensed personal financial advice. Each future runtime identity requires its own authentication, least-privilege tool manifest, logs, tests, cost approval and human escalation.

## 9. Ten shared services

S01 Asset & Instrument Registry; S02 Data Quality & Provenance; S03 News, Source & Macro Calendar; S04 Cross-Asset Intelligence; S05 Quant & Forecast Evaluation; S06 Strategy Validation Lab; S07 Portfolio Risk & Stress; S08 Broker Intelligence; S09 Evidence Vault & Decision Ledger; S10 Identity, Security & Policy.

Shared services provide reusable capabilities. They do not own council decisions and must not leak one asset's evidence or decision state into another asset's dossier.

## 10. Standard workflow

`DISCOVER → IDENTIFY → INGEST → VALIDATE → ANALYZE → DEBATE → RISK REVIEW → HUMAN RESEARCH REVIEW → SHADOW EVALUATION → PERIODIC AUDIT`

1. Registry resolves canonical instrument, venue and contract.
2. Data/provenance service validates time, source, schema and quality.
3. Authorized departments independently analyze the same point-in-time dataset.
4. Think Tank records bull/bear arguments, counter-evidence and critic findings.
5. Quant/validation checks robustness and look-ahead/leakage.
6. Capital Command evaluates total cost and portfolio-level risk.
7. Independent Risk & Audit may veto or suspend.
8. ARIAN PRIME consolidates the dossier; Owner decides sensitive next steps.
9. No research status or approval in this architecture enables live orders.

## 11. Standard dossier contract

Every output includes: unique run ID; division and department; canonical instrument and venue; timeframe; as-of UTC; source and dataset IDs/hashes; data-quality state; method/parameter version; evidence and counter-evidence; assumptions; limitations; scenarios; invalidation conditions; cost/risk flags; reviewer disposition; and audit event references.

Allowed research dispositions: ACCEPT_FOR_REVIEW, REJECT, NO_TRADE, CONFLICTED_NO_TRADE, INSUFFICIENT_EVIDENCE, BLOCKED_BY_RISK_OR_AUDIT. No BUY/SELL output is authorized by the organizational registry.

## 12. Authority and prohibitions

- Owner is final human authority for sensitive actions.
- ARIAN PRIME coordinates only; it has no veto override or trade permission.
- Analysts propose; independent reviewers review; risk/audit vetoes; owner approves permitted sensitive scope.
- Self-asserted identity/role strings and caller-provided approval booleans are not trusted authentication.
- Until server-side identity, signed scoped approval, atomic nonce consumption and end-to-end boundary enforcement exist, sensitive actions fail closed.
- Live orders remain disabled. No broker credentials, withdrawal access, external publication, paid services or irreversible actions without explicit approval.
- No fabricated prices, volumes, news, broker facts, trader histories, fills or performance.
- MGX is an internal research and governance concept, not a regulated stock exchange, broker, custodian or licensed adviser.

## 13. Implementation truth

The architecture and registry describe roles and boundaries. They do not establish that people, agents, queues, feeds, councils, dashboards, data providers or external services are deployed. GitHub stores source and runs CI; the local MT5 terminal is required for actual EA compilation and testing.

## 14. Structural acceptance gates

- Exactly four unique core divisions.
- Exactly twelve unique departments; D01–D11 each have one primary division owner; D12 belongs only to independent oversight.
- Exactly six market halls and ten shared services.
- Exactly seven asset-council functions and four debate seats.
- Exactly one independent oversight office, direct to Owner and unoverridable.
- All existing 16-role thought, financial advisory and assistant blueprints cross-checked by tests.
- No division, department, assistant or council has live order permissions.
- Unknown IDs, duplicate ownership, missing charters or invalid oversight relationships fail validation.
- Full Python CI passes on the exact branch head before this structural phase is marked CI-verified.

## 15. Source of truth and implementation

- `mgx/organization.py`: canonical division ownership, independent oversight, shared services and structural validation.
- `mgx/departments.py`: twelve detailed department charters.
- `mgx/market_halls.py`: six market-hall routing contracts.
- `mgx/councils.py`: seven-seat council composition and lifecycle.
- `mgx/think_tank.py`: sixteen thought-role blueprints and evidence synthesis.
- `mgx/trusted_assistants.py`: sixteen least-privilege assistant blueprints.
- `docs/MGX_MASTER_ORGANIZATIONAL_ARCHITECTURE.md`: this master charter.

Run:
```bash
python -m unittest mgx.tests.test_organization -v
python -m unittest discover -s mgx/tests -v
```


## Target architecture expansion

The four-division organization in this document is the current research baseline. The proposed seven-institution target operating model, twelve target market halls and twenty additional cross-cutting financial controls are defined separately in [MGX Financial Market Ecosystem v2](MGX_FINANCIAL_MARKET_ECOSYSTEM_V2.md). Existing modules are preserved during transition; target taxonomy must not be confused with deployed capabilities.

## 16. OMNIBRAIN cross-disciplinary think-tank overlay

The OMNIBRAIN layer is defined in `docs/MGX_OMNIBRAIN_THINK_TANK.md` and implemented as deterministic registry/review contracts in `mgx/omnibrain.py`. It adds 24 cross-disciplinary command desks while preserving the four divisions, twelve departments, six halls, ten shared services and existing thought/adviser/assistant blueprints. Each desk maps to one existing primary department and optional supporting departments; no duplicate department ownership is created.

OMNIBRAIN formalizes the seven-function asset council, four-sided bull/bear/critic/judge debate, twelve-stage research workflow, fail-closed review dispositions and forecast calibration. A passing review only becomes READY_FOR_HUMAN_REVIEW; it never becomes a trade instruction or execution authorization. Independent D12 veto remains unoverridable. The 24 desks are blueprints, not deployed staff or autonomous agents.

---

## Canonical Advanced Financial Intelligence Architecture (2026-12-04)

The canonical MGX architecture incorporates the 16-engine financial-intelligence capability map defined in [MGX Advanced Financial Intelligence Architecture](MGX_ADVANCED_FINANCIAL_INTELLIGENCE_ARCHITECTURE.md). These are capability domains routed through the existing OMNIBRAIN and canonical service owners; they are not 16 duplicate runtimes, duplicate departments or claims of 16 active autonomous agents.

The authoritative integration registry is `mgx/financial_intelligence_architecture.py`. Existing broker, prop-compliance, risk, portfolio, data-integrity, strategy-validation, scenario, geometry, crisis, memory and governance modules remain authoritative in their bounded domains. New work must extend these modules through versioned contracts and adapters, not create competing registries or ledgers.

Canonical precedence: Data Integrity → Regime/Opportunity Research → Adversarial Research & Supreme Council → Strategy Validation → Adaptive Selection of validated versions → Portfolio/Risk & Scenario Analysis → Prop Rules (where applicable) → Independent D12 Risk/Compliance Veto → Owner Human Review. A failed upstream gate cannot be cleared downstream. D12 veto is independent and non-overridable.

Every research result must retain point-in-time UTC, instrument/venue identity, source/evidence IDs, dataset hash, quality and rights status, engine/model versions, uncertainty, costs, counter-evidence, risk/prop findings and audit references. Missing or unknown critical evidence fails closed.

No engine in this architecture grants order execution, changes risk limits, or autonomously promotes a model. `READY_FOR_HUMAN_REVIEW` is not trade authorization. Live actions remain disabled pending trusted identity, scoped human approval, independent review, validation and separate operational acceptance.

---

## MGX Market Intelligence & Entry Discovery System (MIEDS)

MIEDS is the canonical evidence collection and entry-discovery layer. Its implementation and release boundaries are specified in [MGX MIEDS](MGX_MIEDS_MARKET_INTELLIGENCE_ENTRY_DISCOVERY.md), with deterministic contracts in `mgx/mieds.py`. It reuses existing data ingestion, quality, market structure, chart geometry, broker, risk, prop-compliance, OMNIBRAIN and Phase 3 journal services. It must not create parallel market feeds, geometry, risk ledgers or execution engines.

MIEDS may produce a directional research opportunity and a price-level map only when the levels and transaction costs are supplied by validated, point-in-time evidence. It now includes a read-only adapter from accepted local Phase 3 MT5 quote events (requiring explicit broker-symbol/contract/rights mapping), stricter quote/MTF/currency/score gates, and a deterministic opportunity scanner that ranks only fresh candidates with confirmed triggers and passed risk/prop gates. It does not connect to a live terminal or create a continuous feed, fabricate quotes, infer unavailable contract values, or grant order authority. Missing evidence yields INSUFFICIENT_DATA / WAIT / NO_TRADE. Independent D12 and prop/risk veto precedence remains mandatory. The 15 Supreme Entry Council seats are role contracts, not deployed autonomous agents.


---

## MGX Real & Prop Account Survival Intelligence

The account-protection control plane is an independent cross-cutting hard gate, not a seventeenth research engine and not a replacement for the existing portfolio-risk or prop-compliance domains. Its contract and limitations are specified in [MGX Real & Prop Account Survival Intelligence](MGX_REAL_PROP_ACCOUNT_SURVIVAL_INTELLIGENCE.md), with implementation in mgx/account_survival.py.

Every account is independently registered and pinned to its own account policy/ruleset. The account Digital Twin evaluates daily and maximum drawdown, timezone/reset boundaries, equity/balance basis, floating P&L, open risk, margin, position size, correlation buckets and payout eligibility. Real accounts without an explicit risk policy and Prop accounts without a fresh, version-pinned rule contract are blocked from new risk.

Precedence is absolute: MIEDS/strategy/entry councils may propose; account survival, portfolio risk and prop compliance independently evaluate; any hard stop blocks; D12 independent veto remains non-overridable; only then may a trusted human review be requested. No approval status is an execution instruction. Emergency pause of new orders is separate from any separately reviewed emergency close; automatic liquidation is disabled.

Current implementation is offline and accepts caller-supplied account snapshots. It does not connect to a broker/MT5 terminal, authenticate official rule sources, or send/cancel/modify/close orders. The Phase 3 account twin journal is local. Live execution remains disabled.


---

## MGX Global Financial Intelligence & Market Awareness Center (GFIMAC)

GFIMAC is the common source/data contract, freshness, quality and evidence-fusion layer for the MGX ecosystem. Its twenty canonical intelligence domains and implementation states are defined in [GFIMAC architecture](MGX_GLOBAL_FINANCIAL_INTELLIGENCE_MARKET_AWARENESS_CENTER.md), implemented as deterministic offline contracts in mgx/gfimac.py.

GFIMAC does not duplicate domain ownership: MIEDS owns entry discovery; Broker Intelligence owns broker evidence; Quant owns research validation; Account Survival owns account-level protection; OMNIBRAIN owns research routing and debate; Phase 3 remains the shared audit journal. A registered domain is not a live collector or active agent. No GFIMAC output overrides risk/prop vetoes or authorizes execution.
