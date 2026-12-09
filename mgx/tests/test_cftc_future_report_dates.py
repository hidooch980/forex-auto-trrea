from __future__ import annotations

import unittest

from mgx.cftc_bpr_import import BPRImportError, import_bpr_table_text
from mgx.cftc_tff_import import CFTCImportError, import_tff_futures_only_csv


class CFTCReportDateTests(unittest.TestCase):
    def test_tff_rejects_report_date_after_import_date(self):
        csv_text = """Market_and_Exchange_Names,Report_Date_as_YYYY-MM-DD,Open_Interest_All,Dealer_Positions_Long_All,Dealer_Positions_Short_All,Dealer_Positions_Spread_All,Asset_Mgr_Positions_Long_All,Asset_Mgr_Positions_Short_All,Asset_Mgr_Positions_Spread_All,Lev_Money_Positions_Long_All,Lev_Money_Positions_Short_All,Lev_Money_Positions_Spread_All,Other_Rept_Positions_Long_All,Other_Rept_Positions_Short_All,Other_Rept_Positions_Spread_All,NonRept_Positions_Long_All,NonRept_Positions_Short_All
EUR FX,2026-12-10,100,1,1,0,1,1,0,1,1,0,1,1,0,1,1
"""
        with self.assertRaisesRegex(CFTCImportError, "report_date_after_import_date"):
            import_tff_futures_only_csv(
                csv_text, imported_at_utc="2026-12-09T12:00:00Z",
            )

    def test_bpr_rejects_report_date_after_import_date(self):
        with self.assertRaisesRegex(BPRImportError, "report_date_after_import_date"):
            import_bpr_table_text(
                "WHEAT|U.S.|4|100|10.0|50|5.0|1000",
                report_date="12/10/2026",
                imported_at_utc="2026-12-09T12:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
