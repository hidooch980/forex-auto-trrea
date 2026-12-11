"""Broker name autocomplete and user-maintained exact server directory.

The built-in list is a discovery index, not a claim that every broker or
server is covered. Exact demo/live server names are user-confirmed because
brokers change server labels and may assign region-specific endpoints.
No passwords, investor passwords, API keys or account credentials are stored.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(os.getenv("BROKER_DIRECTORY_DB", "data/broker_directory.sqlite3"))

# Broker-name discovery catalog only. Exact server names are never fabricated.
BROKERS: tuple[dict[str, Any], ...] = (
    {"name": "Exness", "aliases": ["Exness Group"]},
    {"name": "IC Markets", "aliases": ["International Capital Markets"]},
    {"name": "Pepperstone", "aliases": []},
    {
        "name": "XM", "aliases": ["XM Global"],
        "iran_market_status": "RESTRICTED_BY_OFFICIAL_POLICY",
        "iran_evidence_urls": ["https://www.xm.com/legal-documents"],
        "iran_evidence_note": "XM states it does not provide services to citizens of Iran.",
    },
    {"name": "FXTM", "aliases": ["ForexTime"]},
    {"name": "HFM", "aliases": ["HotForex"]},
    {"name": "Tickmill", "aliases": []},
    {"name": "FP Markets", "aliases": ["First Prudential Markets"]},
    {"name": "Admirals", "aliases": ["Admiral Markets"]},
    {"name": "AvaTrade", "aliases": []},
    {
        "name": "RoboForex", "aliases": [],
        "entity_type": "broker",
        "service_model": "CFD_BROKERAGE",
        "integration_eligibility": "NO_ORDER_ROUTE_FOR_IRAN_RESIDENTS",
        "iran_market_status": "RESTRICTED_BY_OFFICIAL_POLICY",
        "iran_evidence_urls": [
            "https://roboforex.com/about/company/regulation/",
            "https://roboforex.com/about/company/documents/",
        ],
        "iran_evidence_note": (
            "RoboForex Ltd identifies Belize FSC licence 9759600 and states in its "
            "official regulation page and current documents page that it does not work "
            "in Iran. Its Client Agreement also lists Iran among restricted territories. "
            "The same official disclosure says RoboForex Ltd and affiliates do not target "
            "EU/EEA/UK clients. Do not infer eligibility from nationality alone; assess "
            "actual residence and contracting entity. No geographic or KYC restriction "
            "may be bypassed with VPN, proxy or false details."
        ),
    },
    {"name": "FBS", "aliases": []},
    {"name": "Octa", "aliases": ["OctaFX"]},
    {"name": "Vantage", "aliases": ["Vantage Markets"]},
    {"name": "Fusion Markets", "aliases": []},
    {"name": "Eightcap", "aliases": []},
    {"name": "BlackBull Markets", "aliases": ["BlackBull"]},
    {"name": "Axi", "aliases": ["AxiTrader"]},
    {"name": "FOREX.com", "aliases": []},
    {"name": "OANDA", "aliases": []},
    {"name": "FxPro", "aliases": []},
    {"name": "Darwinex", "aliases": []},
    {"name": "ThinkMarkets", "aliases": []},
    {"name": "Swissquote", "aliases": []},
    {"name": "Dukascopy", "aliases": []},
    {"name": "JustMarkets", "aliases": ["JustForex"]},
    {"name": "Deriv", "aliases": []},
    {
        "name": "VT Markets", "aliases": [],
        "iran_market_status": "RESTRICTED_BY_OFFICIAL_POLICY",
        "iran_evidence_urls": ["https://get.vtmarkets.help/hc/en-us/articles/37317976020377-Which-countries-are-accepted-for-registration"],
        "iran_evidence_note": "VT Markets states it does not accept residents of Iran and cannot accept POI/POA documents issued by restricted countries.",
    },
    {"name": "PU Prime", "aliases": []},
    {"name": "Moneta Markets", "aliases": []},
    {"name": "Blueberry Markets", "aliases": []},
    {"name": "Capital.com", "aliases": []},
    {"name": "CMC Markets", "aliases": []},
    {"name": "IG", "aliases": ["IG Markets"]},
    {"name": "Saxo", "aliases": ["Saxo Bank"]},
    {"name": "Interactive Brokers", "aliases": ["IBKR"]},
    {
        "name": "FundedNext", "aliases": ["Funded Next"], "entity_type": "prop_firm",
        "service_model": "SIMULATED_EVALUATION_ONLY",
        "real_market_execution": False,
        "client_funds_custody": False,
        "integration_eligibility": "NO_BROKER_ORDER_ROUTE",
        "iran_market_status": "IRAN_RESIDENTS_RESTRICTED_CFD_PAGE_AND_FUTURES_TERMS",
        "iran_evidence_urls": [
            "https://fundednext.com/api-doc/terms-of-service",
            "https://help.fundednext.com/en/articles/8020080-are-any-countries-restricted-on-fundednext-cfds",
            "https://fundednext.com/cfd-challenge-terms",
            "https://fundednext.com/api_docs/futures-challenge-terms",
            "https://helpfutures.fundednext.com/en/articles/17228971-are-any-countries-restricted-on-fundednext-futures",
        ],
        "iran_evidence_note": (
            "FundedNext is a prop firm, not a retail broker; all programme activity is simulated. "
            "Its current CFD Challenge Terms page carries a Jurisdictional Restrictions notice "
            "listing Iran for residents (page footer), while the CFD Help FAQ and General Terms "
            "section 5.3 enumerate other CFD restricted countries but omit Iran. The General Terms "
            "section 5.4 and Futures terms explicitly list Iran for Futures residents. This is a "
            "document-level inconsistency for CFD eligibility; treat Iranian residents as RESTRICTED "
            "pending written product-specific confirmation. The reviewed restrictions are stated "
            "in terms of residence; do not infer a blanket nationality-only ban for Iranian nationals "
            "residing elsewhere. Never bypass geographic or KYC restrictions with VPN, proxy or false details."
        ),
    },
    {
        "name": "FTMO", "aliases": [], "entity_type": "prop_firm",
        "iran_market_status": "CONDITIONAL_EEA_NATIONALITY_EXCEPTION",
        "iran_evidence_urls": ["https://ftmo.com/en/faq/who-can-join-ftmo/"],
        "iran_evidence_note": (
            "FTMO CFDs excludes Iranian nationals and residents, except Iranian nationals "
            "with verified EEA residency documents and a traditional bank account in their "
            "name at an EEA bank, subject to FTMO verification. Iranian residents remain excluded."
        ),
    },
    {
        "name": "IFC Markets", "aliases": ["IFCM"],
        "entity_type": "broker",
        "service_model": "STP_AS_DESCRIBED_BY_PROVIDER",
        "iran_market_status": "IRAN_FACING_PRESENCE_ACCEPTANCE_REQUIRES_WRITTEN_CONFIRMATION",
        "iran_evidence_urls": [
            "https://www.ifcmarkets.com/fa/farsi-landing",
            "https://www.ifcmarkets.com/en/ifc-markets",
            "https://www.ifcmarkets.com/en/global-broker.html",
            "https://www.ifcmarkets.com/en/registration-private-area",
            "https://www.ifcmarkets.com/en/faqs",
            "https://www.ifcmarkets.com/pdf_files/Customer_Agreement.pdf",
        ],
        "iran_evidence_note": (
            "The provider operates an official Persian/Iran-facing site and registration "
            "flow. Its legal page identifies IFCMARKETS. CORP., incorporated in the British "
            "Virgin Islands, registration 669838, and declares BVI FSC certificate "
            "SIBA/L/14/1073; this is the provider's disclosure and must be independently "
            "checked against the regulator register. The public restricted-resident list "
            "on the reviewed Iran-facing legal page names the US, BVI and Russia but does "
            "not name Iran. This is not a guarantee of acceptance: the Customer Agreement "
            "requires application approval and reserves broad refusal/termination rights. "
            "The provider describes its model as STP. Its FAQ says withdrawals generally "
            "must use the same payment system used for deposit and third-party payments are "
            "not accepted. For Iran residents, obtain written confirmation of the exact "
            "contracting entity, KYC acceptance, available deposit route and a tested "
            "withdrawal route before funding. Do not treat Persian pages or a selectable "
            "country field as approval."
        ),
    },
    {
        "name": "LiteFinance", "aliases": ["LiteForex"],
        "entity_type": "broker",
        "service_model": "CFD_BROKERAGE_ECN_STP_AS_DESCRIBED_BY_PROVIDER",
        "iran_market_status": "IRAN_SWAP_FREE_ELIGIBILITY_ONLY_ONBOARDING_UNCONFIRMED",
        "iran_evidence_urls": [
            "https://www.litefinance.org/trading/account-types/islamic-no-swap/",
            "https://www.litefinance.org/company/documents/",
            "https://www.litefinance.org/company/registered-offices/",
            "https://www.litefinance.org/amlpolicy/",
            "https://www.litefinance.org/support/faq/",
            "https://www.litefinance.org/trading/payment-method/",
        ],
        "iran_evidence_note": (
            "The provider's Swap-Free page explicitly lists Iran among countries whose "
            "residents receive automatic Swap-Free account status. This is an account "
            "pricing feature, NOT proof that an Iranian resident is accepted for onboarding. "
            "The legal documents identify three materially different entities: Liteforex "
            "(Europe) Ltd, a CySEC-regulated Cyprus investment firm (HE230122, licence "
            "093/08); LiteFinance Investment Limited, a Mauritius FSC-licensed investment "
            "dealer (GB20025921); and LiteFinance Global LLC, St Vincent & the Grenadines "
            "(931 LLC 2021), for which the provider states there is no regulator, no "
            "complaints authority and no compensation scheme. The provider explicitly says "
            "Global LLC does not serve EEA residents; do not assume which entity will "
            "contract with a customer based only on website access. Obtain the exact entity "
            "and written residence acceptance before registration. AML policy requires "
            "identity and recent proof of address, rejects third-party payments, and generally "
            "requires withdrawals to return through the same payment system/account and "
            "currency used for deposit. Iran-specific deposit/withdrawal rails and successful "
            "withdrawal availability are NOT VERIFIED. No funding recommendation until "
            "the legal entity, KYC acceptance and a lawful withdrawal route are confirmed."
        ),
    },
    {
        "name": "Investizo", "aliases": [],
        "entity_type": "broker",
        "service_model": "OFFSHORE_CFD_BROKERAGE",
        "regulatory_status": "NO_VERIFIED_FOREX_BROKER_LICENSE",
        "risk_class": "HIGH_OFFSHORE_REGULATORY_RISK",
        "iran_market_status": "IRAN_NOT_NAMED_BUT_CATCH_ALL_RESTRICTIONS_WRITTEN_CONFIRMATION_REQUIRED",
        "iran_evidence_urls": [
            "https://investizo.com/fa/contacts?language_switch=true",
            "https://investizo.com/registration",
            "https://investizo.com/fa/docs/terms-of-use",
            "https://investizo.com/faq",
            "https://investizo.com/docs/deposit-withdrawal-policy.pdf",
            "https://fsasvg.com/warning-notice-horizoncfds/",
            "https://www.cbr.ru/eng/inside/warning-list/detail/?id=11444",
        ],
        "iran_evidence_note": (
            "Investizo LTD identifies itself as a St Vincent and the Grenadines business "
            "company, number 25432 BC 2019; this is corporate registration, not a verified "
            "forex/investment-dealer licence. SVG FSA states it does NOT issue forex/broker "
            "licences and does not regulate BCs/LLCs conducting forex brokerage; those "
            "firms must obtain authorisation where clients are located. The official "
            "Investizo registration/contact pages exclude EEA residents and several other "
            "jurisdictions, ending with 'some other countries'; Iran is not explicitly "
            "named in the reviewed notice, but this catch-all prevents treating silence as "
            "acceptance. Registration country selector and historical 2023 Iran promotion "
            "do not prove onboarding eligibility. Obtain written confirmation for both "
            "citizenship and residence before any account action. Official FAQ requires "
            "KYC and proof of address. Withdrawal policy permits delays for AML checks and "
            "does not verify a usable lawful Iran payment rail. Bank of Russia lists "
            "Investizo/Investizo LTD for signs of illegal professional securities-market "
            "participant activity (warning listing, not a court finding). Overall classify "
            "as high offshore regulatory risk; MGX must not recommend funding or route orders."
        ),
    },
)

def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""
        CREATE TABLE IF NOT EXISTS broker_servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            broker_name TEXT NOT NULL COLLATE NOCASE,
            platform TEXT NOT NULL,
            environment TEXT NOT NULL,
            server_name TEXT NOT NULL COLLATE NOCASE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, broker_name, platform, environment, server_name)
        )
    """)
    con.commit()
    return con

def search_brokers(user_id: int, query: str = "", limit: int = 30) -> list[dict[str, Any]]:
    q = str(query or "").strip().casefold()
    found: dict[str, dict[str, Any]] = {}
    for broker in BROKERS:
        names = [broker["name"], *broker["aliases"]]
        if not q or any(q in name.casefold() for name in names):
            found[broker["name"].casefold()] = {
                "name": broker["name"], "source": "catalog",
                "entity_type": broker.get("entity_type", "broker"),
                "service_model": broker.get("service_model", "BROKERAGE_OR_UNASSESSED"),
                "regulatory_status": broker.get("regulatory_status", "NOT_ASSESSED"),
                "risk_class": broker.get("risk_class", "NOT_ASSESSED"),
                "real_market_execution": broker.get("real_market_execution"),
                "client_funds_custody": broker.get("client_funds_custody"),
                "integration_eligibility": broker.get("integration_eligibility", "ASSESSMENT_REQUIRED"),
                "iran_market_status": broker.get("iran_market_status", "NOT_ASSESSED"),
                "iran_evidence_urls": list(broker.get("iran_evidence_urls", ())),
                "iran_evidence_note": broker.get("iran_evidence_note", ""),
            }
    with _connect() as con:
        rows = con.execute(
            "SELECT DISTINCT broker_name FROM broker_servers WHERE user_id=? ORDER BY broker_name",
            (user_id,),
        ).fetchall()
    for row in rows:
        name = row["broker_name"]
        if not q or q in name.casefold():
            found.setdefault(name.casefold(), {"name": name, "source": "saved", "entity_type": "unknown"})
    return sorted(found.values(), key=lambda item: item["name"].casefold())[:max(1, min(int(limit), 50))]

def list_servers(user_id: int, broker_name: str, platform: str = "mt5", environment: str | None = None) -> list[dict[str, Any]]:
    broker = str(broker_name or "").strip()
    if not broker:
        return []
    if platform not in {"mt4", "mt5"}:
        raise ValueError("Only MT4 and MT5 server directories are supported.")
    if environment is not None and environment not in {"demo", "live"}:
        raise ValueError("Environment must be demo or live.")
    sql = "SELECT id, broker_name, platform, environment, server_name FROM broker_servers WHERE user_id=? AND broker_name=? COLLATE NOCASE AND platform=?"
    args: list[Any] = [user_id, broker, platform]
    if environment:
        sql += " AND environment=?"
        args.append(environment)
    sql += " ORDER BY environment, server_name"
    with _connect() as con:
        return [dict(row) for row in con.execute(sql, args).fetchall()]

def save_server(user_id: int, broker_name: str, platform: str, environment: str, server_name: str) -> dict[str, Any]:
    broker = str(broker_name or "").strip()
    server = str(server_name or "").strip()
    if not broker or len(broker) > 100:
        raise ValueError("Broker name is required and must be at most 100 characters.")
    if platform not in {"mt4", "mt5"}:
        raise ValueError("Only MT4 and MT5 server directories are supported.")
    if environment not in {"demo", "live"}:
        raise ValueError("Environment must be demo or live.")
    if not server or len(server) > 160:
        raise ValueError("Exact server name is required and must be at most 160 characters.")
    with _connect() as con:
        con.execute(
            """INSERT OR IGNORE INTO broker_servers
            (user_id, broker_name, platform, environment, server_name)
            VALUES (?, ?, ?, ?, ?)""",
            (user_id, broker, platform, environment, server),
        )
        row = con.execute(
            """SELECT id, broker_name, platform, environment, server_name
            FROM broker_servers WHERE user_id=? AND broker_name=? COLLATE NOCASE
            AND platform=? AND environment=? AND server_name=? COLLATE NOCASE""",
            (user_id, broker, platform, environment, server),
        ).fetchone()
    return dict(row)
