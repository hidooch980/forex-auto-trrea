import csv
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_export_evidence import archive_raw_mt5_export
from mgx.mt5_normalization_evidence import (
    NormalizationEvidenceError, archive_normalized_mt5_export,
    verify_normalized_mt5_export,
)


RAW_METADATA = {
    "export_format": "MT5_HTML_DEALS_EXPORT",
    "account": "123456",
    "server": "Broker-Demo",
    "currency": "USD",
    "period_start": "2026-12-01T00:00:00Z",
    "period_end": "2026-12-08T23:59:59Z",
    "timezone": "Europe/Berlin",
    "exported_at": "2026-12-09T12:00:00Z",
    "operator_label": "operator-A",
    "normalization_mapping_version": "mt5-deals-csv.v1",
}
TRANSFORMATION = {
    "mapping_version": "mt5-deals-csv.v1",
    "transformation_description": "Manual field mapping; source rows preserved",
    "operator_label": "operator-A",
    "transformed_at": "2026-12-09T13:00:00Z",
}


class MT5NormalizationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.incoming = self.root / "incoming"
        self.incoming.mkdir()
        self.raw_source = self.incoming / "raw.html"
        self.raw_source.write_bytes(b"<html>original raw export</html>")
        self.normalized_source = self.incoming / "normalized.csv"
        self.normalized_source.write_text(
            "account,server,currency,deal,order,position,symbol,magic,deal_type,entry,reason,volume,price,profit,commission,swap,fee,time_msc,deal_time,comment\n"
            "123456,Broker-Demo,USD,70001,80001,90001,EURUSD,42,0,0,0,0.10,1.1,0,-0.35,0,0,1796803200123,1796803200,test\n",
            encoding="utf-8",
        )
        self.evidence = self.root / "evidence"
        raw = archive_raw_mt5_export(self.raw_source, self.evidence, RAW_METADATA)
        self.raw_manifest = Path(raw["manifest_path"]).relative_to(self.evidence)

    def test_normalized_archive_links_to_raw_manifest_and_hash(self):
        result = archive_normalized_mt5_export(
            self.normalized_source, self.evidence, self.raw_manifest, TRANSFORMATION
        )
        manifest = Path(result["manifest_path"]).relative_to(self.evidence)
        verified = verify_normalized_mt5_export(self.evidence, manifest)
        self.assertTrue(verified["valid"])
        self.assertEqual(verified["raw_sha256"], result["raw_sha256"])
        self.assertEqual(verified["normalized_sha256"], result["normalized_sha256"])
        self.assertEqual(verified["scope"]["account"], "123456")
        self.assertEqual(verified["transformation"]["mapping_version"], "mt5-deals-csv.v1")
        self.assertEqual(verified["mapping_accuracy"], "NOT_INDEPENDENTLY_VERIFIED")
        self.assertFalse(verified["execution_allowed"])

    def test_normalized_bytes_tampering_is_detected(self):
        result = archive_normalized_mt5_export(
            self.normalized_source, self.evidence, self.raw_manifest, TRANSFORMATION
        )
        archived = self.evidence / result["normalized_export_ref"]
        archived.write_bytes(b"tampered")
        manifest = Path(result["manifest_path"]).relative_to(self.evidence)
        with self.assertRaisesRegex(NormalizationEvidenceError, "hash_or_size_mismatch"):
            verify_normalized_mt5_export(self.evidence, manifest)

    def test_mapping_version_must_match_raw_intake_contract(self):
        wrong = {**TRANSFORMATION, "mapping_version": "other.v9"}
        with self.assertRaisesRegex(NormalizationEvidenceError, "does_not_match"):
            archive_normalized_mt5_export(
                self.normalized_source, self.evidence, self.raw_manifest, wrong
            )

    def test_normalized_archive_never_overwrites(self):
        archive_normalized_mt5_export(
            self.normalized_source, self.evidence, self.raw_manifest, TRANSFORMATION
        )
        with self.assertRaisesRegex(NormalizationEvidenceError, "already_exists"):
            archive_normalized_mt5_export(
                self.normalized_source, self.evidence, self.raw_manifest, TRANSFORMATION
            )

    def test_naive_transformation_timestamp_rejected(self):
        wrong = {**TRANSFORMATION, "transformed_at": "2026-12-09T13:00:00"}
        with self.assertRaisesRegex(NormalizationEvidenceError, "must_include_timezone"):
            archive_normalized_mt5_export(
                self.normalized_source, self.evidence, self.raw_manifest, wrong
            )

    def test_raw_manifest_tampering_breaks_link(self):
        result = archive_normalized_mt5_export(
            self.normalized_source, self.evidence, self.raw_manifest, TRANSFORMATION
        )
        raw_manifest_file = self.evidence / self.raw_manifest
        raw_manifest_file.write_text("{}", encoding="utf-8")
        manifest = Path(result["manifest_path"]).relative_to(self.evidence)
        with self.assertRaises(NormalizationEvidenceError):
            verify_normalized_mt5_export(self.evidence, manifest)


if __name__ == "__main__":
    unittest.main()
