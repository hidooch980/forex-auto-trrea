import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_source_evidence import (
    SourceEvidenceError,
    archive_source_document,
    verify_source_document,
)


class PropFirmSourceEvidenceTests(unittest.TestCase):
    def test_archive_and_verify_real_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "official rules.pdf"
            source.write_bytes(b"%PDF-1.4\nexample official source bytes")
            root = base / "evidence"
            archived = archive_source_document(source, root)
            verified = verify_source_document(
                archived["source_document_ref"], root, archived["sha256"],
            )
            self.assertTrue(verified["valid"])
            self.assertEqual(verified["size_bytes"], len(source.read_bytes()))
            self.assertEqual(archived["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())

    def test_changed_file_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "rules.pdf"
            source.write_bytes(b"original")
            root = base / "evidence"
            archived = archive_source_document(source, root)
            (root / archived["source_document_ref"]).write_bytes(b"changed")
            with self.assertRaisesRegex(SourceEvidenceError, "hash_mismatch"):
                verify_source_document(archived["source_document_ref"], root, archived["sha256"])

    def test_missing_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(SourceEvidenceError, "missing_or_outside"):
                verify_source_document("archive/missing.pdf", directory, "a" * 64)

    def test_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(SourceEvidenceError, "safe_relative"):
                verify_source_document("../outside.pdf", directory, "a" * 64)

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            outside = base / "outside.pdf"
            outside.write_bytes(b"outside")
            root = base / "evidence"
            root.mkdir()
            (root / "escape.pdf").symlink_to(outside)
            with self.assertRaises(SourceEvidenceError):
                verify_source_document("escape.pdf", root, hashlib.sha256(b"outside").hexdigest())

    def test_duplicate_archive_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "rules.pdf"
            source.write_bytes(b"same content")
            root = base / "evidence"
            archive_source_document(source, root)
            with self.assertRaisesRegex(SourceEvidenceError, "already_exists"):
                archive_source_document(source, root)

    def test_source_must_be_outside_evidence_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "evidence"
            root.mkdir()
            source = root / "private.pdf"
            source.write_bytes(b"local")
            with self.assertRaisesRegex(SourceEvidenceError, "outside_evidence_root"):
                archive_source_document(source, root)

    def test_manifest_tamper_does_not_change_file_verification(self):
        # The file hash authenticates only archived bytes; manifest metadata is not
        # a signature or publisher-authenticity proof.
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "rules.pdf"
            source.write_bytes(b"document")
            root = base / "evidence"
            archived = archive_source_document(source, root)
            Path(archived["manifest_path"]).write_text('{"tampered": true}')
            result = verify_source_document(
                archived["source_document_ref"], root, archived["sha256"],
            )
            self.assertTrue(result["valid"])


if __name__ == "__main__":
    unittest.main()
