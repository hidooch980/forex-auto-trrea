"""Curated official source metadata for MGX institutional intelligence.

Entries are REGISTERED_UNVERIFIED. This catalogue does not fetch, poll,
authenticate, license or validate any live feed.
"""
from __future__ import annotations

from mgx.gfimac import CostClass, SourceContract, SourceStatus


def official_market_sources() -> tuple[SourceContract, ...]:
    """Return official primary-source contracts with conservative unverified status."""
    rows = (
        SourceContract(
            source_id="BIS_FX_GLOBAL_CODE",
            provider_name="Bank for International Settlements / Global Foreign Exchange Committee",
            source_type="OFFICIAL_MARKET_CONDUCT_STANDARD",
            official_url="https://www.bis.org/committees/mc/fx-global-code",
            data_categories=("fx_market_conduct", "execution_governance", "risk_compliance_guidance"),
            terms_reference="https://www.bis.org/committees/mc/fx-global-code",
            cost_class=CostClass.FREE,
            rate_limit_reference="static_official_publication_no_api_polling",
            coverage=("GLOBAL_FX_WHOLESALE_MARKET",),
            auth_method="none_public_document",
            update_cadence_seconds=31536000,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
        SourceContract(
            source_id="CFTC_TFF_WEEKLY",
            provider_name="US Commodity Futures Trading Commission",
            source_type="OFFICIAL_REGULATORY_DATASET",
            official_url="https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if",
            data_categories=("institutional_positioning", "financial_futures_open_interest"),
            terms_reference="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
            cost_class=CostClass.FREE,
            rate_limit_reference="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
            coverage=("CFTC_TFF_FINANCIAL_FUTURES",),
            auth_method="none_public_reporting_environment",
            update_cadence_seconds=604800,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
        SourceContract(
            source_id="CFTC_BANK_PARTICIPATION_MONTHLY",
            provider_name="US Commodity Futures Trading Commission",
            source_type="OFFICIAL_REGULATORY_DATASET",
            official_url="https://www.cftc.gov/MarketReports/index.htm",
            data_categories=("aggregate_bank_futures_positioning",),
            terms_reference="https://www.cftc.gov/MarketReports/index.htm",
            cost_class=CostClass.FREE,
            rate_limit_reference="official_monthly_report_publication",
            coverage=("US_BANKS", "NON_US_BANKS", "REPORTABLE_FUTURES_MARKETS"),
            auth_method="none_public_document",
            update_cadence_seconds=2592000,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
        SourceContract(
            source_id="CFTC_MARKET_SURVEILLANCE",
            provider_name="US Commodity Futures Trading Commission",
            source_type="OFFICIAL_REGULATORY_GUIDANCE",
            official_url="https://www.cftc.gov/IndustryOversight/MarketSurveillance/CFTCMarketSurveillanceProgram/index.htm",
            data_categories=("market_surveillance_guidance", "market_integrity"),
            terms_reference="https://www.cftc.gov/IndustryOversight/MarketSurveillance/CFTCMarketSurveillanceProgram/index.htm",
            cost_class=CostClass.FREE,
            rate_limit_reference="static_official_publication_no_api_polling",
            coverage=("US_DERIVATIVES_MARKETS",),
            auth_method="none_public_document",
            update_cadence_seconds=31536000,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
        SourceContract(
            source_id="ESMA_MARKET_INTEGRITY",
            provider_name="European Securities and Markets Authority",
            source_type="OFFICIAL_REGULATORY_GUIDANCE",
            official_url="https://www.esma.europa.eu/esmas-activities/markets-and-infrastructure/market-integrity",
            data_categories=("market_abuse_rules", "insider_dealing_guidance", "market_manipulation_guidance"),
            terms_reference="https://www.esma.europa.eu/esmas-activities/markets-and-infrastructure/market-integrity",
            cost_class=CostClass.FREE,
            rate_limit_reference="static_official_publication_no_api_polling",
            coverage=("EU_FINANCIAL_INSTRUMENTS",),
            auth_method="none_public_document",
            update_cadence_seconds=31536000,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
        SourceContract(
            source_id="IOSCO_DERIVATIVES_SURVEILLANCE",
            provider_name="International Organization of Securities Commissions",
            source_type="OFFICIAL_SUPERVISORY_STANDARD",
            official_url="https://www.iosco.org/library/pubdocs/pdf/IOSCOPD689.pdf",
            data_categories=("derivatives_surveillance_standards", "post_trade_surveillance_guidance"),
            terms_reference="https://www.iosco.org/library/pubdocs/pdf/IOSCOPD689.pdf",
            cost_class=CostClass.FREE,
            rate_limit_reference="static_official_publication_no_api_polling",
            coverage=("GLOBAL_DERIVATIVES_MARKETS",),
            auth_method="none_public_document",
            update_cadence_seconds=31536000,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        ),
    )
    for source in rows:
        source.validate()
    return rows
