from __future__ import annotations

import unittest

from mgx.cftc_tff_import import (
    CFTCImportError,
    import_tff_futures_only_csv,
)

HEADER = (
    "Market_and_Exchange_Names,Report_Date_as_YYYY_MM_DD,Open_Interest_All,"
    "Dealer_Positions_Long_All,Dealer_Positions_Short_All,Dealer_Positions_Spread_All,"
    "Asset_Mgr_Positions_Long_All,Asset_Mgr_Positions_Short_All,Asset_Mgr_Positions_Spread_All,"
    "Lev_Money_Positions_Long_All,Lev_Money_Positions_Short_All,Lev_Money_Positions_Spread_All,"
    "Other_Rept_Positions_Long_All,Other_Rept_Positions_Short_All,Other_Rept_Positions_Spread_All,"
    "NonRept_Positions_Long_All,NonRept_Positions_Short_All"
)
ROW = (
    '"EURO FX - CHICAGO MERCANTILE EXCHANGE",2026-12-01,10000,'
    "1000,900,100,2000,1800,200,3000,2500,100,1000,900,50,500,600"
)
NOW = "2026-12-08T12:00:00Z"


class CFTCTFFImportTests(unittest.TestCase):
    def test_imports_all_five_aggregate_categories_with_provenance(self):
        report = import_tff_futures_only_csv(HEADER + "\n" + ROW + "\n", imported_at_utc=NOW)
        self.assertEqual(report.source_id, "CFTC_TFF_WEEKLY")
        self.assertEqual(report.dataset_id, "gpe5-46if")
        self.assertEqual(report.row_count, 1)
        self.assertEqual(report.snapshot_count, 5)
        self.assertEqual(report.provenance_status, "UNVERIFIED_IMPORT")
        self.assertEqual(report.raw_sha256, __import__("hashlib").sha256((HEADER + "\n" + ROW + "\n").encode()).hexdigest())
        dealer = next(x for x in report.snapshots if x.category == "DEALER_INTERMEDIARY")
        self.assertEqual(dealer.long_contracts, 1000)
        self.assertEqual(dealer.spreading_contracts, 100)
        self.assertEqual(report.trade_signal, "NO_TRADE")
        self.assertFalse(report.execution_allowed)

    def test_accepts_socrata_api_header_names(self):
        header = HEADER.lower().replace("asset_mgr_positions_long_all", "asset_mgr_positions_long")
        header = header.replace("asset_mgr_positions_short_all", "asset_mgr_positions_short")
        header = header.replace("asset_mgr_positions_spread_all", "asset_mgr_positions_spread")
        header = header.replace("lev_money_positions_long_all", "lev_money_positions_long")
        header = header.replace("lev_money_positions_short_all", "lev_money_positions_short")
        header = header.replace("lev_money_positions_spread_all", "lev_money_positions_spread")
        header = header.replace("other_rept_positions_long_all", "other_rept_positions_long")
        header = header.replace("other_rept_positions_short_all", "other_rept_positions_short")
        header = header.replace("other_rept_positions_spread_all", "other_rept_positions_spread")
        header = header.replace("nonrept_positions_long_all", "nonrept_positions_long")
        header = header.replace("nonrept_positions_short_all", "nonrept_positions_short")
        report = import_tff_futures_only_csv(header + "\n" + ROW + "\n", imported_at_utc=NOW)
        self.assertEqual(report.snapshot_count, 5)

    def test_rejects_missing_columns_and_bad_counts(self):
        with self.assertRaisesRegex(CFTCImportError, "required_or_ambiguous_column"):
            import_tff_futures_only_csv("market,date\nX,2026-12-01\n", imported_at_utc=NOW)
        bad = ROW.replace(",1000,900,100,", ",oops,900,100,")
        with self.assertRaisesRegex(CFTCImportError, "must_be_nonnegative_integer"):
            import_tff_futures_only_csv(HEADER + "\n" + bad + "\n", imported_at_utc=NOW)

    def test_rejects_future_or_non_utc_import_timestamp(self):
        with self.assertRaisesRegex(CFTCImportError, "imported_at_must_be_utc_iso8601"):
            import_tff_futures_only_csv(HEADER + "\n" + ROW, imported_at_utc="2026-12-08T12:00:00")
        with self.assertRaisesRegex(CFTCImportError, "imported_at_must_be_utc_iso8601"):
            import_tff_futures_only_csv(HEADER + "\n" + ROW, imported_at_utc="2026-12-08T12:00:00+01:00")

    def test_rejects_conflicting_duplicate_market_category(self):
        conflict = ROW.replace(",1000,900,100,", ",1100,900,100,")
        with self.assertRaisesRegex(CFTCImportError, "conflicting_duplicate"):
            import_tff_futures_only_csv(HEADER + "\n" + ROW + "\n" + conflict + "\n", imported_at_utc=NOW)

    def test_rejects_blank_required_positions_and_zero_open_interest(self):
        blank = ROW.replace(",1000,900,100,", ",,900,100,")
        with self.assertRaisesRegex(CFTCImportError, "must_be_nonnegative_integer"):
            import_tff_futures_only_csv(HEADER + "\n" + blank, imported_at_utc=NOW)
        zero = ROW.replace(",10000,1000,", ",0,1000,")
        with self.assertRaisesRegex(CFTCImportError, "snapshot_invalid:open_interest_must_be_positive"):
            import_tff_futures_only_csv(HEADER + "\n" + zero, imported_at_utc=NOW)


if __name__ == "__main__":
    unittest.main()
