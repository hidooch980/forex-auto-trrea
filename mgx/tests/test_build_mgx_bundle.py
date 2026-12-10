import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.build_mgx_bundle import build_bundle


class BuildMgxBundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.dist = self.repo / "dist"
        self.output = self.repo / "dist"
        self.repo.mkdir()
        (self.repo / "mgx" / "contracts").mkdir(parents=True)
        (self.repo / "mgx" / "contracts" / "quotes_v2.schema.json").write_text("{}", encoding="utf-8")
        (self.repo / "mgx" / "contracts" / "registry.json").write_text('{"contract_version":"1.0"}', encoding="utf-8")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "MGX_UNIFIED_ARCHITECTURE.md").write_text("# architecture\n", encoding="utf-8")
        (self.repo / "docs" / "MGX_SHARED_CONTRACT_REGISTRY.md").write_text("# shared contracts\n", encoding="utf-8")
        (self.repo / "mt5" / "docs").mkdir(parents=True)
        (self.repo / "mt5" / "docs" / "MGX_EA_DATA_CONTRACT.md").write_text("# contract\n", encoding="utf-8")
        self.dist.mkdir()
        self.addCleanup(self.temp.cleanup)

    def test_absent_ex5_reports_g2_not_run_and_writes_checksums(self):
        result = build_bundle(
            repository_root=self.repo, source_dist=self.dist,
            output_root=self.output, commit="1234567890abcdef",
        )
        self.assertEqual(result["ex5_count"], 0)
        self.assertEqual(result["status"], "G2 NOT RUN")
        status = (result["bundle"] / "G2_STATUS.txt").read_text(encoding="utf-8")
        self.assertIn("G2 NOT RUN", status)
        self.assertTrue((result["bundle"] / "SHA256SUMS").is_file())
        self.assertTrue((result["bundle"] / "project" / "mgx" / "contracts" / "quotes_v2.schema.json").is_file())
        self.assertTrue((result["bundle"] / "project" / "mgx" / "contracts" / "registry.json").is_file())
        self.assertTrue((result["bundle"] / "project" / "docs" / "MGX_SHARED_CONTRACT_REGISTRY.md").is_file())

    def test_only_existing_ex5_and_manifests_are_copied_without_compilation(self):
        for name in ("EA1.ex5", "EA2.ex5", "EA3.ex5", "EA4.ex5"):
            (self.dist / name).write_bytes(name.encode("ascii"))
        for name in ("EA1_BUILD_MANIFEST.txt", "EA2_BUILD_MANIFEST.txt",
                     "EA3_BUILD_MANIFEST.txt", "EA4_BUILD_MANIFEST.txt"):
            (self.dist / name).write_text("compile_errors=0\n", encoding="utf-8")
        (self.dist / "source.mq5").write_text("not copied", encoding="utf-8")
        result = build_bundle(
            repository_root=self.repo, source_dist=self.dist,
            output_root=self.output, commit="abcdef1234567890",
        )
        self.assertEqual(result["ex5_count"], 4)
        self.assertEqual(result["manifest_count"], 4)
        self.assertIn("G2 REVIEW REQUIRED", result["status"])
        self.assertEqual(len(list((result["bundle"] / "artifacts" / "ex5").rglob("*.ex5"))), 4)
        self.assertEqual(len(list((result["bundle"] / "artifacts" / "manifests").rglob("*_BUILD_MANIFEST.txt"))), 4)
        self.assertFalse(any(result["bundle"].rglob("*.mq5")))
        sums = (result["bundle"] / "SHA256SUMS").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(b"EA1.ex5").hexdigest(), sums)

    def test_existing_bundle_is_never_overwritten(self):
        (self.output / "mgx_bundle_1234567").mkdir()
        with self.assertRaises(FileExistsError):
            build_bundle(
                repository_root=self.repo, source_dist=self.dist,
                output_root=self.output, commit="1234567",
            )


if __name__ == "__main__":
    unittest.main()
