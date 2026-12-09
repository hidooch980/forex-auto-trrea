import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_export_evidence import (
    ExportEvidenceError, archive_raw_mt5_export, verify_raw_mt5_export,
)


def metadata(**changes):
    value = {
        "export_format": "MT5_HTML_DEALS_EXPORT",
        "account": "123456",
        "server": "Broker-Demo",
        "currency": "USD",
        "period_start": "2026-12-01T00:00:00Z",
        "period_end": "2026-12-08T23:59:59Z",
        "timezone": "Europe/Berlin",
        "exported_at": "2026-12-09T12:00:00Z",
        "operator_label": "local-operator",
        "normalization_mapping_version": "mt5-deals-csv.v1",
    }
    value.update(changes)
    return value


class MT5RawExportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "broker-history.html"
        self.source.write_bytes(b"<html>original broker export</html>")
        self.evidence = self.root / "evidence"

    def test_archive_preserves_exact_original_bytes_and_manifest_scope(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        raw = self.evidence / result["raw_export_ref"]
        self.assertEqual(raw.read_bytes(), self.source.read_bytes())
        self.assertEqual(result["raw_sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["metadata"]["account"], "123456")
        self.assertEqual(manifest["metadata"]["period_start"], "2026-12-01T00:00:00Z")
        self.assertEqual(manifest["normalization"]["status"], "NOT_PERFORMED")
        self.assertEqual(manifest["authenticity"], "NOT_VERIFIED")
        self.assertFalse(manifest["execution_allowed"])

    def test_verify_raw_export_and_metadata(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        manifest_rel = Path(result["manifest_path"]).relative_to(self.evidence)
        verified = verify_raw_mt5_export(self.evidence, manifest_rel)
        self.assertTrue(verified["valid"])
        self.assertEqual(verified["raw_sha256"], result["raw_sha256"])
        self.assertEqual(verified["metadata"]["server"], "Broker-Demo")

    def test_tampered_raw_bytes_are_detected(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        (self.evidence / result["raw_export_ref"]).write_bytes(b"tampered")
        manifest_rel = Path(result["manifest_path"]).relative_to(self.evidence)
        with self.assertRaisesRegex(ExportEvidenceError, "hash_or_size_mismatch"):
            verify_raw_mt5_export(self.evidence, manifest_rel)

    def test_manifest_hash_tampering_is_rejected(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        manifest = Path(result["manifest_path"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["raw_sha256"] = "0" * 64
        manifest.write_text(json.dumps(data), encoding="utf-8")
        manifest_rel = manifest.relative_to(self.evidence)
        with self.assertRaisesRegex(ExportEvidenceError, "hash_or_size_mismatch"):
            verify_raw_mt5_export(self.evidence, manifest_rel)

    def test_duplicate_archive_is_not_overwritten(self):
        archive_raw_mt5_export(self.source, self.evidence, metadata())
        with self.assertRaisesRegex(ExportEvidenceError, "already_exists"):
            archive_raw_mt5_export(self.source, self.evidence, metadata())

    def test_missing_scope_metadata_rejected(self):
        with self.assertRaisesRegex(ExportEvidenceError, "account_required"):
            archive_raw_mt5_export(self.source, self.evidence, metadata(account=" "))

    def test_naive_datetime_rejected(self):
        with self.assertRaisesRegex(ExportEvidenceError, "timezone"):
            archive_raw_mt5_export(
                self.source, self.evidence, metadata(period_start="2026-12-01T00:00:00")
            )

    def test_inverted_period_rejected(self):
        with self.assertRaisesRegex(ExportEvidenceError, "period_end_before"):
            archive_raw_mt5_export(
                self.source, self.evidence,
                metadata(period_start="2026-12-09T00:00:00Z", period_end="2026-12-08T00:00:00Z"),
            )

    def test_source_must_be_outside_evidence_root(self):
        self.evidence.mkdir()
        inside = self.evidence / "inside.csv"
        inside.write_text("data")
        with self.assertRaisesRegex(ExportEvidenceError, "outside_evidence_root"):
            archive_raw_mt5_export(inside, self.evidence, metadata())

    def test_path_traversal_manifest_rejected(self):
        with self.assertRaisesRegex(ExportEvidenceError, "safe_relative"):
            verify_raw_mt5_export(self.evidence, "../manifest.json")

    def test_manifest_raw_path_traversal_rejected(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        manifest = Path(result["manifest_path"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["raw_export_ref"] = "../outside.html"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        manifest_rel = manifest.relative_to(self.evidence)
        with self.assertRaisesRegex(ExportEvidenceError, "safe_relative"):
            verify_raw_mt5_export(self.evidence, manifest_rel)

    def test_malformed_normalization_manifest_fails_closed(self):
        result = archive_raw_mt5_export(self.source, self.evidence, metadata())
        manifest = Path(result["manifest_path"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["normalization"] = None
        manifest.write_text(json.dumps(data), encoding="utf-8")
        manifest_rel = manifest.relative_to(self.evidence)
        with self.assertRaisesRegex(ExportEvidenceError, "normalization_state"):
            verify_raw_mt5_export(self.evidence, manifest_rel)


if __name__ == "__main__":
    unittest.main()
