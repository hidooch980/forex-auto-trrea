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
            "residing elsewhere. This product-specific broker rule is separate from MGX app connectivity: MGX does not detect or block VPNs and does not infer residence from IP. Never bypass geographic or KYC restrictions with VPN, proxy or false details."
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

# Evidence-led jurisdiction assessment. A missing/ambiguous official statement is
# deliberately represented as UNVERIFIED, never as permission to onboard.
BROKER_RESEARCH: dict[str, dict[str, Any]] = {
    "Exness": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_AND_EEA_RESIDENTS",
        "iran_evidence_urls": ["https://www.exness.com/regulation/", "https://get.exness.help/hc/en-us/articles/5714316735378-Can-I-verify-an-Exness-account-from-a-foreign-country"],
        "iran_evidence_note": "Official regulation disclosure excludes residents of Iran and Europe/EEA/UK from the relevant Exness entities. Exness says nationals of restricted countries may be considered only when permanently and legally resident in a supported country with valid POI/POA; eligibility is residence- and entity-specific. Do not infer approval from a foreign IP or temporary stay.",
    },
    "IC Markets": {
        "iran_market_status": "RESTRICTED_ACCOUNT_ORIGIN_IRAN",
        "iran_evidence_urls": ["https://www.icmarkets-global.com/en/company/aml-policy"],
        "iran_evidence_note": "The official AML policy says IC Markets cannot open accounts originating from Iran. This is a direct account-origin restriction; exact treatment of an Iranian national legally resident elsewhere must be confirmed with the contracting entity.",
    },
    "Pepperstone": {
        "regulatory_status": "MULTI_ENTITY_REGULATED_GROUP_ENTITY_MATCH_REQUIRED",
        "regulatory_review_urls": [
            "https://pepperstonegroup.com/en/regulated-offices",
            "https://pepperstone.com/en-eu/help-and-support/opening-an-account/is-pepperstone-licensed-and-regulated/",
            "https://www.asic.gov.au/online-services/search-asic-s-registers/professional-registers/",
        ],
        "regulatory_review_note": "Pepperstone publicly identifies separately regulated group entities across Australia (ASIC), UK (FCA), Cyprus (CySEC), Germany (BaFin), UAE (DFSA/CMA), Kenya (CMA) and The Bahamas (SCB). This is group-level disclosure, not proof that every client contracts with every entity. Match the exact legal entity, licence scope, domain and client agreement before account approval. An old 2019 Iran non-residency form is not a current country-acceptance schedule.",
        "iran_market_status": "IRAN_RESIDENCY_LEGACY_FORM_REQUIRES_CURRENT_CONFIRMATION",
        "iran_evidence_urls": ["https://files.pepperstone.com/legal/GLOBAL/Pepperstone_Group_Limited_Non_Residency_Form_Original_May_2019.pdf"],
        "iran_evidence_note": "An official Pepperstone non-residency declaration dated 2019 required the signer to declare they did not permanently reside in Iran and to provide recent proof of residence. This document is old and is not a current restricted-country schedule; classify as unresolved pending current entity-specific confirmation. Do not use the separate affiliate-country list as proof of retail-client restrictions.",
    },
    "LiteFinance": {
        "regulatory_status": "MULTI_ENTITY_CYSEC_AND_MAURITIUS_DISCLOSED_SVG_GLOBAL_LLC_NOT_A_FOREX_LICENCE",
        "regulatory_review_urls": [
            "https://www.cysec.gov.cy/en-GB/entities/investment-firms/cypriot/37642/",
            "https://www.cysec.gov.cy/entities/investment-firms/approved-domains/",
            "https://www.litefinance.org/company/documents/",
            "https://www.litefinance.org/company/registered-offices/",
            "https://svgfsa.com/wp-content/uploads/2022/02/UNLICENSED-FOREX.pdf",
        ],
        "regulatory_review_note": "CySEC's official register lists Liteforex (Europe) Ltd, licence 093/08, company 230122, and its approved domains. LiteFinance separately states LiteFinance Investment Limited holds Mauritius FSC investment-dealer licence GB20025921; that licence claim was not independently confirmed against an FSC register in this pass. LiteFinance Global LLC is registered in SVG, but SVG FSA states forex brokerage is not licensed there; company registration is not a forex licence. Each entity has different protections and territory rules; verify the exact contracting entity and licence scope.",
        "iran_market_status": "IRAN_SWAP_FREE_ELIGIBILITY_ONLY_ONBOARDING_UNCONFIRMED",
        "iran_evidence_urls": [
            "https://www.litefinance.org/trading/account-types/islamic-no-swap/",
            "https://www.litefinance.org/company/documents/",
            "https://www.litefinance.org/company/registered-offices/",
            "https://www.litefinance.org/amlpolicy/",
            "https://www.litefinance.org/support/faq/",
            "https://www.litefinance.org/trading/payment-method/",
        ],
        "iran_evidence_note": "Iran appearing in the provider's swap-free eligibility material is NOT proof of account onboarding approval. LiteFinance operates multiple legal entities: the CySEC-regulated Liteforex (Europe) Ltd, the Mauritius entity, and the SVG-registered LiteFinance Global LLC. The global entity says it does not serve EEA residents; its published terms also disclose no compensation scheme for that entity. The provider states withdrawals are generally returned through the same payment system used for deposit. The exact entity, Iran residence eligibility, accepted payment method and same-name withdrawal route remain NOT VERIFIED. Do not infer access or approval from a swap-free list.",
    },
    "Investizo": {
        "regulatory_status": "NO_VERIFIED_FOREX_BROKER_LICENSE_OFFSHORE_REGISTRATION_ONLY",
        "regulatory_review_urls": [
            "https://www.cbr.ru/eng/inside/warning-list/detail/?id=11444",
            "https://svgfsa.com/wp-content/uploads/2022/02/UNLICENSED-FOREX.pdf",
            "https://investizo.com/fa/contacts?language_switch=true",
        ],
        "regulatory_review_note": "The Bank of Russia warning list names Investizo / Investizo LTD and identifies signs of illegal professional securities-market participant activity; this is a regulator warning, not a court judgment. SVG FSA states it does NOT issue forex/broker licences and does not regulate BCs/LLCs conducting forex brokerage; SVG company registration is not a forex broker licence. No verified financial-services broker licence was established in this review. Treat as high offshore regulatory risk; do not recommend funding or route orders.",
        "iran_market_status": "IRAN_NOT_NAMED_BUT_CATCH_ALL_RESTRICTIONS_WRITTEN_CONFIRMATION_REQUIRED",
        "iran_evidence_urls": [
            "https://investizo.com/fa/contacts?language_switch=true",
            "https://investizo.com/registration",
            "https://investizo.com/fa/docs/terms-of-use",
            "https://investizo.com/faq",
            "https://investizo.com/docs/deposit-withdrawal-policy.pdf",
            "https://svgfsa.com/wp-content/uploads/2022/02/UNLICENSED-FOREX.pdf",
            "https://www.cbr.ru/eng/inside/warning-list/detail/?id=11444",
        ],
        "iran_evidence_note": "Iran is not explicitly named in the reviewed client terms, but broad legal restrictions require written confirmation of residence, citizenship, entity and payment routes. This is separate from the material regulatory warning: SVG registration is corporate registration, not a verified forex licence; SVG FSA says it does NOT issue forex/broker licences, and the Bank of Russia warning is a regulator warning, not a court finding. Given the high offshore regulatory risk, MGX must not recommend funding or route orders.",
    },
    "FXTM": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS",
        "iran_evidence_urls": ["https://www.fxtm.com/about-us/fxtm-faq/", "https://www.fxtm.com/en/help/my-profile/registration-and-verification/documents-required-for-account-verification/"],
        "iran_evidence_note": "FXTM's official FAQ and Exinity regional disclosure list the Islamic Republic of Iran among countries whose residents are not served. Multiple FXTM group entities exist; the actual contracting entity and residence must still be checked.",
    },
    "HFM": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS",
        "iran_evidence_urls": ["https://www.hfm.com/load_terms?file=HFSV%2F2026-02_HFSV_Account_Opening_Agreement_2026-02.pdf"],
        "iran_evidence_note": "The current HFM account-opening agreement states HFM does not offer services to residents of jurisdictions including Iran. Entity-specific terms still govern the account.",
    },
    "Tickmill": {
        "iran_market_status": "IRAN_SERVICES_NOT_DIRECTED_OR_AVAILABLE",
        "iran_evidence_urls": ["https://www.tickmill.com/about/licences-and-regulation/"],
        "iran_evidence_note": "Tickmill's official group licensing page says its services and information are not directed at or intended for access by persons in Iran or other jurisdictions where offering would be unlawful. Treat Iran as unavailable absent a written entity-specific exception.",
    },
    "FP Markets": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS",
        "iran_evidence_urls": ["https://www.fpmarkets.com/terms-conditions/"],
        "iran_evidence_note": "FP Markets' official terms explicitly state services are not offered to residents of the Islamic Republic of Iran. The group has several legal entities; the same terms also list EEA residents among restricted jurisdictions.",
    },
    "Admirals": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://admiralmarkets.com/start-trading/documents"],
        "iran_evidence_note": "No current official, accessible Iran-specific onboarding statement was verified in this review. This is not evidence of acceptance. Obtain written confirmation of residence, citizenship treatment, contracting entity, deposits and withdrawals before any application or funding.",
    },
    "AvaTrade": {
        "iran_market_status": "RESTRICTED_IRAN_APPLICANTS",
        "iran_evidence_urls": ["https://support.avatrade.com/hc/de/articles/360017588538-Akzeptiert-AvaTrade-weltweit-Kunden"],
        "iran_evidence_note": "AvaTrade's official Help Centre says it currently does not accept clients from Iran. The published list is country/client based; confirm how it treats Iranian citizens who have established legal residence elsewhere.",
    },
    "FBS": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://fbs.com/legal"],
        "iran_evidence_note": "No current official Iran-specific client eligibility statement was verified in this review. Do not treat website access or a country selector as approval; request written confirmation for the relevant entity, nationality, residence, KYC and withdrawal route.",
    },
    "Octa": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS_AND_ACCESS",
        "iran_evidence_urls": ["https://www.octabroker.com/company/legal-documents/"],
        "iran_evidence_note": "The official legal page for Versustrategy Inc (Saint Lucia, registration 2025-00917) says the entity does not provide services to residents of Iran and also disclaims access from Iran. It additionally restricts EU residents/access; this is a material obstacle for EEA residents.",
    },
    "Vantage": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS_UNDER_FATF_CALL_FOR_ACTION_POLICY",
        "iran_evidence_urls": [
            "https://global.vantagehelpcenter.com/hc/en-us/articles/10565539182351-What-countries-does-Vantage-not-accept-clients-from",
            "https://www.fatf-gafi.org/en/publications/High-risk-and-other-monitored-jurisdictions/call-for-action-october-2026.html",
            "https://global.vantagehelpcenter.com/hc/en-us/articles/11253467709839-Why-can-t-I-register-as-an-IB",
        ],
        "iran_evidence_note": "Correction to the earlier IB-only assessment: Vantage's official retail-client country policy says it does not offer products or services in jurisdictions on the FATF High-Risk Jurisdictions subject to a Call for Action list. FATF's 30 October 2026 list explicitly includes Iran. Vantage separately lists Iran as ineligible for its IB programme. Therefore the reviewed policy supports a restriction for Iran-resident retail applicants as well as IB applicants; nationality-only treatment for Iranian nationals legally resident elsewhere is not established and must be confirmed with the contracting entity.",
    },
    "Fusion Markets": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_APPLICANTS",
        "iran_evidence_urls": ["https://fusionmarkets.com/faq/account-opening"],
        "iran_evidence_note": "Fusion Markets' official account-opening FAQ lists Iran among regions blocked from opening accounts. Confirm the applicable entity and treatment of nationals legally resident outside Iran.",
    },
    "Eightcap": {
        "iran_market_status": "BROKER_UNVERIFIED_PROP_CHALLENGE_RESTRICTED",
        "iran_evidence_urls": ["https://www.eightcap.com/en/legal-documents/", "https://challenges.eightcap.com/wp-content/uploads/2026/02/Eightcap-Challenges-Rules-and-Conditions.pdf"],
        "iran_evidence_note": "The Eightcap retail brokerage legal page reviewed did not establish a current Iran-specific client ban or acceptance. Separately, Eightcap Challenges is a simulated prop programme and its February 2026 rules prohibit citizens OR residents of Iran, with discretionary exception for passport holders who demonstrate residence in a non-restricted country. Do not conflate the prop challenge with the broker account.",
    },
    "BlackBull Markets": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_AND_EEA_UK_RESIDENTS",
        "iran_evidence_urls": ["https://blackbull.com/en/support/restricted-countries/"],
        "iran_evidence_note": "BlackBull's official restricted-country page explicitly lists Iran as not onboarded and separately says its offer is not intended for residents of the European Union or United Kingdom. This is not a viable route for Iran residents or EEA residents under the reviewed policy.",
    },
    "Axi": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS",
        "iran_evidence_urls": ["https://dfsasupport.axi.com/en-US/axidfsa--axicorp-prod/article/y_HI6hwW-why-cant-i-see-my-country-on-the-list-to-open-an-account"],
        "iran_evidence_note": "Axi's official support page lists Iran among countries unavailable for onboarding and warns applicants not to select a false residence; proof of residence may be required and incorrect details can lead to account closure.",
    },
    "FOREX.com": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://www.forex.com/en/about-us/regulation/"],
        "iran_evidence_note": "The official regulation page identifies multiple group regulators/entities but the reviewed page does not provide an Iran-specific eligibility decision. The contracting entity, current residence eligibility and nationality handling remain unverified; no acceptance should be inferred.",
    },
    "OANDA": {
        "iran_market_status": "IRAN_RESTRICTED_IN_AUSTRALIA_APPLICATION_FLOW_ENTITY_SCOPE",
        "iran_evidence_urls": ["https://oanda.eappform.com/initiate.aspx"],
        "iran_evidence_note": "The official OANDA Australia corporate application explicitly excludes applicants from Iran. This is evidence for the OANDA Australia Pty Ltd application flow, not a universal conclusion for every OANDA entity or every product; confirm exact contracting entity and residence.",
    },
    "FxPro": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS_CFD",
        "iran_evidence_urls": ["https://www.fxpro.com/about/licences", "https://www.fxpro.com/documents/legal-information"],
        "iran_evidence_note": "FxPro's official licensing and legal pages state it does not offer CFDs to residents of Iran. Products and services depend on residence and contracting entity; do not treat this as a nationality-only rule.",
    },
    "Darwinex": {
        "iran_market_status": "TERRITORY_ELIGIBILITY_UNVERIFIED",
        "iran_evidence_urls": ["https://help.darwinex.com/apply-for-a-darwinex-account"],
        "iran_evidence_note": "Darwinex requires identity and proof of current residence and says services may be unavailable in certain territories, but the reviewed official application guidance does not enumerate Iran. Iran acceptance is therefore unverified, not approved.",
    },
    "ThinkMarkets": {
        "iran_market_status": "COUNTRY_SELECTOR_AND_ENTITY_CHECK_REQUIRED",
        "iran_evidence_urls": ["https://www.thinkmarkets.com/en/help-centre/manage-my-account/"],
        "iran_evidence_note": "ThinkMarkets says eligibility depends on whether the applicant's country of residence appears in its live application country selector. The reviewed public help page does not name Iran; selector presence alone would still not guarantee KYC approval. Written confirmation and exact entity required.",
    },
    "Swissquote": {
        "iran_market_status": "IRAN_RESIDENCY_AND_BANKING_ROUTE_UNVERIFIED",
        "iran_evidence_urls": ["https://www.swissquote.com/en-ch/become-client/open-account"],
        "iran_evidence_note": "Swissquote's public opening page describes identity checks and initial deposits from a bank account in the customer's own name and lists countries eligible for digital onboarding/initial-deposit processing. Iran is not in that digital list, but the page says other countries may use video identification; this does not prove a blanket Iran ban or acceptance. Obtain direct confirmation of residence, account type and bank funding route.",
    },
    "Dukascopy": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS",
        "iran_evidence_urls": ["https://www.dukascopy.com/swiss/english/about/faq/?mob=0", "https://www.dukascopy.bank/faq/?getloc=faq03c09"],
        "iran_evidence_note": "Dukascopy Bank's official FAQ says it does not open accounts for residents of Iran. Its multi-currency account FAQ also lists Iran among excluded resident countries. This is a residence restriction, not a blanket nationality conclusion.",
    },
    "JustMarkets": {
        "iran_market_status": "SANCTIONS_CLAUSE_ONLY_IRAN_ONBOARDING_UNVERIFIED",
        "iran_evidence_urls": ["https://justmarkets.com/legal-documents"],
        "iran_evidence_note": "JustMarkets' current legal page excludes residents and citizens of named jurisdictions and countries subject to international sanctions, but the reviewed list does not explicitly name Iran. The catch-all sanctions wording means silence is not acceptance; verify the exact entity, residence, nationality, KYC and payment rails in writing.",
    },
    "Deriv": {
        "iran_market_status": "COUNTRY_AND_PRODUCT_ELIGIBILITY_UNVERIFIED",
        "iran_evidence_urls": ["https://deriv.com/terms-and-conditions/general-terms-of-use"],
        "iran_evidence_note": "Deriv's general terms say services are provided only to residents of certain countries, that country availability can change, and the account entity depends on residence and product. The reviewed terms do not enumerate Iran; obtain the current product- and entity-specific country list and written confirmation.",
    },
    "PU Prime": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_RESIDENTS_AND_IRAN_DOCUMENTS",
        "iran_evidence_urls": ["https://helpcenter.puprime.com/hc/en-001/articles/13314292883599-Does-PU-Prime-accept-clients-from-all-countries", "https://pl.puprime.com/forex-trading-account/"],
        "iran_evidence_note": "PU Prime's official Help Centre says residents of Iran are not eligible to register and also says it does not accept POI/POA documents issued by Iran, even if the applicant resides elsewhere. Registration remains subject to entity and compliance review.",
    },
    "Moneta Markets": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_CLIENTS",
        "iran_evidence_urls": ["https://help.monetamarkets.com/hc/en-us/articles/55899994899993-Does-Moneta-Markets-accept-clients-from-all-countries"],
        "iran_evidence_note": "Moneta Markets' official Help Centre lists Iran among countries from which it cannot onboard clients and directs applicants to obtain country-specific confirmation. The page also applies FATF and sanctions restrictions.",
    },
    "Blueberry Markets": {
        "iran_market_status": "RESTRICTED_FOR_IRAN_APPLICANTS",
        "iran_evidence_urls": ["https://blueberrymarkets.com/de/trading/trading-conditions/", "https://help.blueberryfutures.com/en/articles/11196038-do-you-restrict-any-countries-from-taking-part-in-blueberry-futures"],
        "iran_evidence_note": "Blueberry Markets' trading-conditions page says it does not accept applications from Iran. Separately, Blueberry Futures' July 2026 rules prohibit Iran residents from signing up, purchasing evaluations or accessing funded accounts. Distinguish the broker and futures/prop products.",
    },
    "Capital.com": {
        "iran_market_status": "NOT_AVAILABLE_FOR_IRAN_RESIDENTS_NATIONALITY_CASE_BY_CASE",
        "iran_evidence_urls": ["https://help.capital.com/hc/en-us/articles/27040372144274-Is-Capital-com-available-in-my-country"],
        "iran_evidence_note": "Capital.com's Help Centre, updated 1 December 2026, lists Iran among unavailable countries. It explicitly says citizens of listed countries who reside elsewhere may contact support for an individual check; this is not automatic approval.",
    },
    "CMC Markets": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://www.cmcmarkets.com/en/legal"],
        "iran_evidence_note": "No current official Iran-specific eligibility statement was verified in this review. CMC operates through jurisdiction-specific entities; written confirmation of residence, nationality treatment, entity, KYC and payment routes is required. No acceptance inferred.",
    },
    "IG": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://www.ig.com/en/legal"],
        "iran_evidence_note": "The reviewed official identity-verification material did not establish Iran-specific acceptance or refusal. IG's contracting entity and available products vary by jurisdiction; request written country-specific confirmation. No acceptance inferred.",
    },
    "Saxo": {
        "iran_market_status": "NOT_VERIFIED_OFFICIAL_IRAN_POLICY",
        "iran_evidence_urls": ["https://www.home.saxo/legal"],
        "iran_evidence_note": "No current official Iran-specific account eligibility statement was verified in this review. Country of residence, entity, sanctions screening and funding-bank rules must be confirmed directly; no acceptance inferred.",
    },
    "Interactive Brokers": {
        "iran_market_status": "SANCTIONS_AND_COUNTRY_REVIEW_REQUIRED_NO_IRAN_DECISION",
        "iran_evidence_urls": ["https://www.interactivebrokers.com/support/faq/content/accept-applicants-country-28216848"],
        "iran_evidence_note": "IBKR accepts applications from most countries but excludes citizens or residents of OFAC-sanctioned or otherwise high-risk countries/regions. The reviewed FAQ does not name Iran, so this is not a definitive Iran decision; current available-country list and compliance approval are required.",
    },
}

# Product specifications are kept separate from jurisdiction research so that
# duplicate broker names cannot overwrite country-eligibility evidence.
BROKER_SMALL_ACCOUNT_RESEARCH: dict[str, dict[str, Any]] = {
    "RoboForex": {
        "small_account_offerings": [{
            "account_name": "ProCent",
            "account_class": "CENT",
            "platforms": ["MT4", "MT5"],
            "minimum_deposit": "10 USD / 10 EUR",
            "minimum_order_volume": {"MT4": "0.1 lots", "MT5": "0.01 lots"},
            "account_denominator": "100 account currency units per 1 base currency unit (e.g. 10 USD displays as 1,000 US cents)",
            "spread_commission": "Floating spread; verify current symbol-specific spread and fees before use",
            "iran_eligibility": "RESTRICTED_BY_OFFICIAL_POLICY",
            "eea_eligibility": "PROVIDER_STATES_IT_DOES_NOT_TARGET_EU_EEA_UK_CLIENTS",
            "evidence_urls": ["https://roboforex.com/forex-trading/trading/cent-account/", "https://roboforex.com/help/faq/payments/what-is-the-minimum-deposit/"],
            "evidence_note": "Official product page lists ProCent as a cent/micro account, 10 USD/EUR minimum, and different MT4/MT5 minimum volumes. The same page states the provider does not work in Iran and does not target EU/EEA/UK clients. Do not onboard or route orders for restricted residents."
        }],
        "small_account_review_status": "PRODUCT_CONFIRMED_RESIDENCE_RESTRICTED",
    },
    "XM": {
        "small_account_offerings": [{
            "account_name": "Micro (XMTrading product page)",
            "account_class": "MICRO",
            "platforms": ["MT4", "MT5"],
            "minimum_deposit": "5 USD (page-specific; verify contracting entity)",
            "minimum_order_volume": {"MT4": "0.01 lots", "MT5": "0.1 lots"},
            "contract_size": "1 Micro lot = 1,000 units of base currency",
            "spread_commission": "Page states spreads from 1 pip and no commission; product/entity-specific",
            "iran_eligibility": "RESTRICTED_BY_OFFICIAL_POLICY",
            "evidence_urls": ["https://www.xmtrading.com/account-types/micro", "https://www.xm.com/legal-documents"],
            "evidence_note": "The XMTrading Micro page publishes the account specifications above. Do not assume the same offer or legal entity applies to every XM domain or country. The broker directory's Iran review marks the relevant XM policy as restricted; product availability is not onboarding approval."
        }],
        "small_account_review_status": "PRODUCT_CONFIRMED_IRAN_RESTRICTED_ENTITY_MATCH_REQUIRED",
    },
    "Exness": {
        "small_account_offerings": [{
            "account_name": "Standard Cent",
            "account_class": "CENT",
            "platforms": ["MT4", "MT5"],
            "minimum_deposit": "Varies by region and payment method; confirm in Personal Area",
            "minimum_order_volume": "0.01 cent lots (100,000 cents); 1 cent lot = 0.01 standard lot = 1,000 base-currency units",
            "spread_commission": "Spread from 0.3 pips; no commission (provider-published starting terms; variable by instrument/entity)",
            "regional_availability": "Available only in certain regions; minimum funding varies by payment method and geography",
            "iran_eligibility": "RESTRICTED_FOR_IRAN_RESIDENTS",
            "evidence_urls": ["https://get.exness.help/hc/en-us/articles/17537782786588-Standard-Cent-account", "https://get.exness.help/hc/en-us/articles/360011554840-What-is-the-minimum-amount-needed-to-start-trading", "https://www.exness.com/regulation/"],
            "evidence_note": "Exness's current Standard Cent specification lists MT4 and MT5, 0.01 cent-lot minimum volume, 1 cent lot as 0.01 standard lot, spreads from 0.3 pips and no commission. The provider says Standard Cent is available only in certain regions and minimum funding varies by payment method and geography. Iran residence is separately marked restricted in the broker's jurisdiction review. Never infer eligibility from IP, VPN or an account selector."
        }],
        "small_account_review_status": "PRODUCT_CONFIRMED_REGIONAL_MINIMUM_IRAN_RESTRICTED",
    },
    "FBS": {
        "small_account_offerings": [{
            "account_name": "Cent",
            "account_class": "CENT",
            "platforms": ["MT4", "MT5"],
            "minimum_deposit": "From 1 USD (published terms; account opening requires partner referral link)",
            "minimum_order_volume": "0.01 cent lots; 0.01 step (verify current symbol specification)",
            "account_denominator": "10 USD deposit is displayed as 1,000 USD cents",
            "spread_commission": "Floating spread from 0.7 pips; commission from 0%",
            "iran_eligibility": "NOT_VERIFIED_OFFICIAL_POLICY_WRITTEN_CONFIRMATION_REQUIRED",
            "evidence_urls": ["https://cdn.fbs.com/docs/Trading_conditions_en.pdf", "https://fbs.com/th/hc/What-is-Cent-account", "https://fbs.com/legal"],
            "evidence_note": "FBS's published terms say Cent accounts are opened only through a Partner referral link, show a minimum deposit from 1 USD and floating spread from 0.7 pips; the FBS help page explains cent denomination. Current Iran acceptance is not established by these product documents. Require written confirmation for the exact legal entity, residence, KYC and withdrawal route before any account action."
        }],
        "small_account_review_status": "PRODUCT_CONFIRMED_IRAN_ONBOARDING_UNVERIFIED",
    },
}
 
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

def _ensure_iran_review(item: dict[str, Any]) -> dict[str, Any]:
    """Mark absent country evidence as unverified; never imply onboarding approval."""
    if item.get("iran_market_status") in {None, "", "NOT_ASSESSED"}:
        item["iran_market_status"] = "NOT_VERIFIED_OFFICIAL_IRAN_POLICY"
        item["iran_evidence_note"] = (
            "No current official Iran-specific eligibility evidence is recorded "
            "in this catalog. Do not infer acceptance or route onboarding; obtain "
            "written confirmation for the applicant's residence, nationality, "
            "contracting entity, KYC and funding/withdrawal route."
        )
    return item


def search_brokers(user_id: int, query: str = "", limit: int = 30) -> list[dict[str, Any]]:
    q = str(query or "").strip().casefold()
    found: dict[str, dict[str, Any]] = {}
    for broker in BROKERS:
        names = [broker["name"], *broker["aliases"]]
        if not q or any(q in name.casefold() for name in names):
            item = {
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
                **BROKER_RESEARCH.get(broker["name"], {}),
                **BROKER_SMALL_ACCOUNT_RESEARCH.get(broker["name"], {}),
            }
            found[broker["name"].casefold()] = _ensure_iran_review(item)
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
