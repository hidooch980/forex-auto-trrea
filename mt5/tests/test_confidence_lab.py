import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

MT5 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MT5))

from confidence_lab import calibrate


class ConfidenceLabTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in (MT5 / "fixtures" / "v4-confidence-demo").iterdir():
            shutil.copyfile(path, self.root / path.name)
        self.paths = [self.root / p for p in (
            "manifest.json", "trades.csv", "costs.csv", "forecasts.csv", "policy.json")]

    def edit_csv(self, index, change):
        path = self.paths[index]
        with path.open(newline="") as stream:
            reader = csv.DictReader(stream)
            rows, names = list(reader), reader.fieldnames
        change(rows)
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=names)
            writer.writeheader()
            writer.writerows(rows)

    def plan(self, **edits):
        value = json.loads(self.paths[-1].read_text())
        self.paths[-1].write_text(json.dumps({**value, **edits}))

    def test_improves_both_baselines_but_no_authorization(self):
        r = calibrate(*self.paths)
        self.assertEqual(r["diagnostic_status"], "RESEARCH_REVIEW_REQUIRED")
        self.assertFalse(r["execution_allowed"])
        self.assertFalse(r["promotion_allowed"])
        self.assertEqual(r["metrics"]["fit_bucket_probability"], [0.3, None, None, 0.7])
        self.assertEqual(r["evaluation"]["positive_labels"], 8)
        self.assertLess(r["metrics"]["brier_calibrated"], r["metrics"]["brier_raw"])
        self.assertLess(r["metrics"]["brier_calibrated"], r["metrics"]["brier_frozen_base_rate"])
        self.assertEqual(r["input_sha256"]["forecasts"], hashlib.sha256(self.paths[3].read_bytes()).hexdigest())

    def test_evaluation_labels_cannot_change_calibration_fit(self):
        original = calibrate(*self.paths)
        self.edit_csv(1, lambda rows: rows[-1].update(net_pnl="25"))
        changed = calibrate(*self.paths)
        self.assertEqual(original["fit"], changed["fit"])
        self.assertEqual(original["metrics"]["fit_bucket_probability"],
                         changed["metrics"]["fit_bucket_probability"])
        self.assertNotEqual(original["metrics"]["brier_calibrated"], changed["metrics"]["brier_calibrated"])

    def test_high_requested_minimum_gain_abstains(self):
        self.plan(min_brier_gain=0.1)
        self.assertEqual(calibrate(*self.paths)["reason"], "CALIBRATION_DID_NOT_BEAT_BOTH_BASELINES_BY_MINIMUM")

    def test_sparse_bucket_abstains_instead_of_extrapolating(self):
        self.edit_csv(3, lambda rows: rows[-1].update(probability_positive="0.4"))
        r = calibrate(*self.paths)
        self.assertEqual(r["reason"], "EVALUATION_BIN_UNSUPPORTED_BY_FIT")
        self.assertIsNone(r["metrics"])

    def test_window_minimum_abstains(self):
        self.plan(min_window_days=9)
        self.assertEqual(calibrate(*self.paths)["reason"], "INSUFFICIENT_WINDOW_EVIDENCE_OR_LABEL_VARIATION")

    def test_forecast_at_or_after_entry_rejected(self):
        self.edit_csv(3, lambda rows: rows[0].update(forecast_utc=rows[0]["entry_utc"]))
        with self.assertRaisesRegex(ValueError, "must precede"):
            calibrate(*self.paths)

    def test_open_label_cannot_leak_across_frozen_boundary(self):
        self.edit_csv(1, lambda rows: rows[0].update(exit_time_utc="2025-02-13T16:00:00Z"))
        with self.assertRaisesRegex(ValueError, "crosses the frozen split"):
            calibrate(*self.paths)

    def test_missing_and_duplicate_forecasts_rejected(self):
        original = self.paths[3].read_bytes()
        for edit in (lambda r: r.pop(), lambda r: r.append(r[-1])):
            self.paths[3].write_bytes(original)
            self.edit_csv(3, edit)
            with self.assertRaises(ValueError):
                calibrate(*self.paths)

    def test_bad_probability_and_plan_rejected(self):
        original = self.paths[3].read_bytes()
        for value in ("nan", "-0.1", "1.01"):
            self.paths[3].write_bytes(original)
            self.edit_csv(3, lambda rows: rows[0].update(probability_positive=value))
            with self.assertRaises(ValueError):
                calibrate(*self.paths)
        self.paths[3].write_bytes(original)
        self.plan(evaluation_start_utc="2025-02-01T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "disjoint"):
            calibrate(*self.paths)

    def test_cli_byte_reproducibility_and_rejects_bad_json(self):
        cmd = [sys.executable, str(MT5 / "confidence_lab.py")]
        for flag, path in zip(("manifest", "trades", "costs", "forecasts", "policy"), self.paths):
            cmd.extend(["--" + flag, str(path)])
        first = subprocess.check_output(cmd)
        self.assertEqual(first, subprocess.check_output(cmd))
        self.paths[-1].write_text('{"schema":1,"schema":1}')
        proc = subprocess.run(cmd, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(proc.stdout)
