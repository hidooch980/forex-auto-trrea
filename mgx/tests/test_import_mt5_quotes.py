from __future__ import annotations

import contextlib
from dataclasses import dataclass
import io
import sys
import unittest
from unittest.mock import patch

from mgx import import_mt5_quotes


@dataclass
class ImportResult:
    rows_read: int
    rows_imported: int
    rows_rejected: int


class ImportMt5QuotesCliTests(unittest.TestCase):
    def test_main_imports_local_csv_and_emits_json_summary(self):
        result = ImportResult(rows_read=3, rows_imported=3, rows_rejected=0)
        output = io.StringIO()
        with patch.object(sys, "argv", [
            "mgx-import", "--csv", "quotes.csv", "--journal", "journal.sqlite",
            "--after-line", "2", "--max-rows", "50", "--actor-ref", "operator",
        ]), patch.object(import_mt5_quotes, "Phase3Journal") as journal_cls, patch.object(
            import_mt5_quotes, "ingest_mt5_csv", return_value=result,
        ) as ingest, contextlib.redirect_stdout(output):
            code = import_mt5_quotes.main()

        self.assertEqual(code, 0)
        journal_cls.assert_called_once_with("journal.sqlite")
        ingest.assert_called_once_with(
            "quotes.csv", journal_cls.return_value, actor_ref="operator",
            after_line=2, max_rows=50,
        )
        self.assertEqual(
            output.getvalue().strip(),
            '{"rows_imported": 3, "rows_read": 3, "rows_rejected": 0}',
        )

    def test_main_returns_two_when_any_rows_are_rejected(self):
        result = ImportResult(rows_read=2, rows_imported=1, rows_rejected=1)
        output = io.StringIO()
        with patch.object(sys, "argv", [
            "mgx-import", "--csv", "quotes.csv", "--journal", "journal.sqlite",
        ]), patch.object(import_mt5_quotes, "Phase3Journal"), patch.object(
            import_mt5_quotes, "ingest_mt5_csv", return_value=result,
        ), contextlib.redirect_stdout(output):
            code = import_mt5_quotes.main()
        self.assertEqual(code, 2)
        self.assertIn('"rows_rejected": 1', output.getvalue())

    def test_required_paths_are_enforced_by_argument_parser(self):
        with patch.object(sys, "argv", ["mgx-import"]), self.assertRaises(SystemExit) as caught:
            import_mt5_quotes.main()
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
