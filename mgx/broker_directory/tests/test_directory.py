import pytest

from mgx.broker_directory.directory import BROKERS, list_servers, save_server, search_brokers


def test_catalog_search_finds_known_broker():
    results = search_brokers(101, "pepper")
    assert results
    assert results[0]["name"] == "Pepperstone"


def test_user_can_save_and_autocomplete_demo_and_live_servers(tmp_path, monkeypatch):
    from mgx.broker_directory import directory
    monkeypatch.setattr(directory, "DB_PATH", tmp_path / "brokers.sqlite3")
    demo = save_server(7, "My Local Broker", "mt5", "demo", "MyBroker-Demo02")
    live = save_server(7, "My Local Broker", "mt5", "live", "MyBroker-Live01")
    assert demo["environment"] == "demo"
    assert live["environment"] == "live"
    assert [x["server_name"] for x in list_servers(7, "My Local Broker", "mt5", "demo")] == ["MyBroker-Demo02"]
    assert [x["server_name"] for x in list_servers(7, "My Local Broker", "mt5", "live")] == ["MyBroker-Live01"]
    assert any(x["name"] == "My Local Broker" for x in search_brokers(7, "local"))


def test_server_entries_are_isolated_by_user(tmp_path, monkeypatch):
    from mgx.broker_directory import directory
    monkeypatch.setattr(directory, "DB_PATH", tmp_path / "brokers.sqlite3")
    save_server(1, "Broker", "mt5", "demo", "Broker-Demo")
    assert list_servers(2, "Broker") == []


@pytest.mark.parametrize("environment", ["paper", "", "DEMO"])
def test_invalid_environment_rejected(environment):
    with pytest.raises(ValueError):
        save_server(1, "Broker", "mt5", environment, "Broker-Demo")


def test_never_accepts_password_field_or_non_mt_platform():
    with pytest.raises(ValueError):
        save_server(1, "Broker", "ctrader", "demo", "Broker-Demo")



def test_ftmo_catalog_entry_is_classified_as_prop_firm_not_broker():
    results = search_brokers(101, "FTMO")
    assert len(results) == 1
    assert results[0]["name"] == "FTMO"
    assert results[0]["entity_type"] == "prop_firm"



def test_iran_facing_broker_candidates_are_evidence_labelled_not_approved():
    results = {item["name"]: item for item in search_brokers(101, "IFC")}
    ifc = results["IFC Markets"]
    assert ifc["iran_market_status"] == "IRAN_FACING_PRESENCE_ACCEPTANCE_REQUIRES_WRITTEN_CONFIRMATION"
    assert ifc["iran_evidence_urls"]
    assert "confirmed" in ifc["iran_evidence_note"].lower() or "confirm" in ifc["iran_evidence_note"].lower()


def test_litefinance_iran_swap_free_is_not_misrepresented_as_onboarding_approval():
    results = {item["name"]: item for item in search_brokers(101, "LiteFinance")}
    lite = results["LiteFinance"]
    assert lite["entity_type"] == "broker"
    assert lite["service_model"] == "CFD_BROKERAGE_ECN_STP_AS_DESCRIBED_BY_PROVIDER"
    assert lite["iran_market_status"] == "IRAN_SWAP_FREE_ELIGIBILITY_ONLY_ONBOARDING_UNCONFIRMED"
    assert len(lite["iran_evidence_urls"]) >= 5
    note = lite["iran_evidence_note"]
    assert "NOT proof" in note
    assert "CySEC" in note
    assert "Mauritius" in note
    assert "no compensation scheme" in note
    assert "EEA residents" in note
    assert "same payment system" in note
    assert "NOT VERIFIED" in note


def test_investizo_is_high_risk_unlicensed_and_iran_acceptance_unconfirmed():
    results = {item["name"]: item for item in search_brokers(101, "Investizo")}
    item = results["Investizo"]
    assert item["entity_type"] == "broker"
    assert item["service_model"] == "OFFSHORE_CFD_BROKERAGE"
    assert item["regulatory_status"] == "NO_VERIFIED_FOREX_BROKER_LICENSE_OFFSHORE_REGISTRATION_ONLY"
    assert item["risk_class"] == "HIGH_OFFSHORE_REGULATORY_RISK"
    assert item["iran_market_status"] == (
        "IRAN_NOT_NAMED_BUT_CATCH_ALL_RESTRICTIONS_WRITTEN_CONFIRMATION_REQUIRED"
    )
    assert len(item["iran_evidence_urls"]) >= 6
    note = item["iran_evidence_note"]
    regulatory_note = item["regulatory_review_note"]
    assert "written confirmation" in note
    assert "corporate registration, not a verified forex licence" in note
    assert "does NOT issue forex/broker licences" in regulatory_note
    assert "not a court judgment" in regulatory_note
    assert "do not recommend funding" in regulatory_note
    assert "HIGH_OFFSHORE_REGULATORY_RISK" == item["risk_class"]



def test_official_iran_restrictions_and_ftmo_conditional_exception_are_explicit():
    xm = search_brokers(101, "XM")[0]
    assert xm["iran_market_status"] == "RESTRICTED_BY_OFFICIAL_POLICY"
    vt = search_brokers(101, "VT Markets")[0]
    assert vt["iran_market_status"] == "RESTRICTED_BY_OFFICIAL_POLICY"
    assert "does not accept residents of Iran" in vt["iran_evidence_note"]
    assert "POI/POA" in vt["iran_evidence_note"]
    assert "https://get.vtmarkets.help/hc/en-us/articles/37317976020377-Which-countries-are-accepted-for-registration" in vt["iran_evidence_urls"]
    ftmo = search_brokers(101, "FTMO")[0]
    assert ftmo["entity_type"] == "prop_firm"
    assert ftmo["iran_market_status"] == "CONDITIONAL_EEA_NATIONALITY_EXCEPTION"
    assert "traditional bank account" in ftmo["iran_evidence_note"]


def test_fundednext_is_prop_firm_and_iran_eligibility_conflict_is_explicit():
    item = search_brokers(101, "FundedNext")[0]
    assert item["entity_type"] == "prop_firm"
    assert item["service_model"] == "SIMULATED_EVALUATION_ONLY"
    assert item["real_market_execution"] is False
    assert item["client_funds_custody"] is False
    assert item["integration_eligibility"] == "NO_BROKER_ORDER_ROUTE"
    assert item["iran_market_status"] == "IRAN_RESIDENTS_RESTRICTED_CFD_PAGE_AND_FUTURES_TERMS"
    assert len(item["iran_evidence_urls"]) == 5
    note = item["iran_evidence_note"]
    assert "residents" in note
    assert "Iran" in note
    assert "CFD Challenge Terms page" in note
    assert "General Terms" in note
    assert "CFD Help FAQ" in note
    assert "Futures" in note
    assert "nationality-only ban" in note
    assert "VPN" in note


def test_ifc_markets_is_iran_facing_but_not_automatically_approved():
    item = search_brokers(101, "IFC Markets")[0]
    assert item["entity_type"] == "broker"
    assert item["service_model"] == "STP_AS_DESCRIBED_BY_PROVIDER"
    assert item["iran_market_status"] == "IRAN_FACING_PRESENCE_ACCEPTANCE_REQUIRES_WRITTEN_CONFIRMATION"
    assert len(item["iran_evidence_urls"]) >= 5
    note = item["iran_evidence_note"]
    assert "BVI FSC" in note
    assert "Customer Agreement" in note
    assert "written confirmation" in note
    assert "withdrawal route" in note
    assert "not a guarantee of acceptance" in note


def test_roboforex_is_restricted_for_iran_residents_and_not_order_routable():
    item = search_brokers(101, "RoboForex")[0]
    assert item["entity_type"] == "broker"
    assert item["service_model"] == "CFD_BROKERAGE"
    assert item["integration_eligibility"] == "NO_ORDER_ROUTE_FOR_IRAN_RESIDENTS"
    assert item["iran_market_status"] == "RESTRICTED_BY_OFFICIAL_POLICY"
    assert "Iran" in item["iran_evidence_note"]
    assert "EU/EEA/UK" in item["iran_evidence_note"]
    assert len(item["iran_evidence_urls"]) == 2


def test_broker_catalog_names_are_unique_case_insensitively():
    names = [item["name"].casefold() for item in BROKERS]
    assert len(names) == len(set(names))

def test_every_catalog_provider_has_explicit_iran_review_status():
    results = search_brokers(101, "", limit=50)
    assert len(results) == len(BROKERS)
    for item in results:
        assert item["entity_type"] in {"broker", "prop_firm"}
        assert item["iran_market_status"] not in {"NOT_ASSESSED", ""}
        assert item["iran_evidence_note"]
    assert search_brokers(101, "Exness")[0]["iran_market_status"] == "RESTRICTED_FOR_IRAN_AND_EEA_RESIDENTS"
    assert search_brokers(101, "IC Markets")[0]["iran_market_status"] == "RESTRICTED_ACCOUNT_ORIGIN_IRAN"
    assert search_brokers(101, "Pepperstone")[0]["iran_market_status"] == "IRAN_RESIDENCY_LEGACY_FORM_REQUIRES_CURRENT_CONFIRMATION"
    assert search_brokers(101, "PU Prime")[0]["iran_market_status"] == "RESTRICTED_FOR_IRAN_RESIDENTS_AND_IRAN_DOCUMENTS"
    assert search_brokers(101, "Interactive Brokers")[0]["iran_market_status"] == "SANCTIONS_AND_COUNTRY_REVIEW_REQUIRED_NO_IRAN_DECISION"


def test_regulatory_review_distinguishes_pepperstone_entities_and_iran_unknown():
    item = search_brokers(101, "Pepperstone")[0]
    assert item["regulatory_status"] == "MULTI_ENTITY_REGULATED_GROUP_ENTITY_MATCH_REQUIRED"
    assert item["iran_market_status"] == "IRAN_RESIDENCY_LEGACY_FORM_REQUIRES_CURRENT_CONFIRMATION"
    note = item["regulatory_review_note"]
    assert "ASIC" in note and "FCA" in note and "CySEC" in note
    assert "not proof that every client contracts with every entity" in note
    assert "current country-acceptance schedule" in note
    assert "https://pepperstonegroup.com/en/regulated-offices" in item["regulatory_review_urls"]


def test_litefinance_regulatory_entities_are_not_collapsed_into_one_license():
    item = search_brokers(101, "LiteFinance")[0]
    assert item["regulatory_status"] == "MULTI_ENTITY_CYSEC_AND_MAURITIUS_DISCLOSED_SVG_GLOBAL_LLC_NOT_A_FOREX_LICENCE"
    note = item["regulatory_review_note"]
    assert "CySEC" in note and "093/08" in note
    assert "GB20025921" in note
    assert "not independently confirmed" in note
    assert "company registration is not a forex licence" in note
    assert item["iran_market_status"] == "IRAN_SWAP_FREE_ELIGIBILITY_ONLY_ONBOARDING_UNCONFIRMED"
    assert "NOT proof" in item["iran_evidence_note"]


def test_micro_and_cent_account_offerings_are_evidence_labelled_and_jurisdiction_aware():
    results = {item["name"]: item for item in search_brokers(101, "", limit=50)}
    expected = {
        "RoboForex": ("ProCent", "CENT", "RESTRICTED_BY_OFFICIAL_POLICY"),
        "XM": ("Micro (XMTrading product page)", "MICRO", "RESTRICTED_BY_OFFICIAL_POLICY"),
        "Exness": ("Standard Cent", "CENT", "RESTRICTED_FOR_IRAN_RESIDENTS"),
        "FBS": ("Cent", "CENT", "NOT_VERIFIED_OFFICIAL_POLICY_WRITTEN_CONFIRMATION_REQUIRED"),
    }
    for broker_name, (account_name, account_class, iran_status) in expected.items():
        item = results[broker_name]
        assert item["small_account_review_status"]
        offering = item["small_account_offerings"][0]
        assert offering["account_name"] == account_name
        assert offering["account_class"] == account_class
        assert offering["iran_eligibility"] == iran_status
        assert offering["evidence_urls"]
        assert offering["evidence_note"]
        assert offering["platforms"] == ["MT4", "MT5"]
    assert results["RoboForex"]["small_account_offerings"][0]["minimum_deposit"] == "10 USD / 10 EUR"
    assert results["XM"]["small_account_offerings"][0]["contract_size"] == "1 Micro lot = 1,000 units of base currency"
    assert "Partner referral link" in results["FBS"]["small_account_offerings"][0]["evidence_note"]
    assert "varies by region" in results["Exness"]["small_account_offerings"][0]["minimum_deposit"].casefold()


def test_catalog_provider_without_iran_metadata_fails_closed(tmp_path, monkeypatch):
    from mgx.broker_directory import directory

    monkeypatch.setattr(directory, "DB_PATH", tmp_path / "brokers.sqlite3")
    monkeypatch.setattr(
        directory,
        "BROKERS",
        ({"name": "Unreviewed Example", "aliases": []},),
    )
    monkeypatch.setattr(directory, "BROKER_RESEARCH", {})

    item = search_brokers(101, "Unreviewed Example")[0]
    assert item["iran_market_status"] == "NOT_VERIFIED_OFFICIAL_IRAN_POLICY"
    assert "Do not infer acceptance" in item["iran_evidence_note"]
