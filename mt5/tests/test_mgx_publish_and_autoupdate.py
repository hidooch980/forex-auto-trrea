import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import mgx_publish_manifest as pub  # noqa: E402

COMMIT = "a" * 40
G2 = (ROOT / ".github/workflows/mgx-g2-windows-metaeditor.yml").read_text(encoding="utf-8")
UPDATER = (ROOT / "mt5/scripts/mgx_autoupdate.ps1").read_text(encoding="utf-8")


def make_evidence(folder, commit=COMMIT, errors="0", tamper=False):
    folder = Path(folder)
    (folder / "G2_environment.txt").write_text("git_commit=%s\nmetaeditor_file_version=5.0.0.6411\n" % commit)
    (folder / "compile_local_stdout.txt").write_text("done\ncompile_local_exit_code=0\n")
    for index, (name, _kind, _src) in enumerate(pub.BINARIES):
        data = (name + "-bytes").encode()
        digest = hashlib.sha256(data).hexdigest().upper()
        (folder / ("%s_20260101T000000000Z.ex5" % name)).write_bytes(data + (b"x" if tamper else b""))
        (folder / ("%s_20260101T000000000Z_BUILD_MANIFEST.txt" % name)).write_text(
            "build_id=20260101T000000000Z\nerror_count=%s\ncompile_errors=%s\nwarning_count=%d\n"
            "ex5_sha256=%s\nsource_sha256=%s\ncompiled_at_utc=2026-01-01T00:00:0%d.0000000Z\n"
            % (errors, errors, index, digest, "B" * 64, index)
        )


class PublishManifestTests(unittest.TestCase):
    def build(self, **kwargs):
        with tempfile.TemporaryDirectory() as temp:
            evidence = Path(temp) / "ev"
            out = Path(temp) / "out"
            evidence.mkdir()
            make_evidence(evidence, **{k: v for k, v in kwargs.items() if k in ("commit", "errors", "tamper")})
            manifest = pub.build_payload(evidence, kwargs.get("publish_commit", COMMIT), "123", "o/r", out, kwargs.get("source_root"))
            sums = (out / "SHA256SUMS.txt").read_text()
            on_disk = json.loads((out / "mgx_manifest.json").read_text())
            names = sorted(p.name for p in out.iterdir())
            return manifest, on_disk, sums, names

    def test_good_evidence_produces_manifest_for_main(self):
        manifest, on_disk, sums, names = self.build()
        self.assertEqual(manifest, on_disk)
        self.assertEqual(manifest["branch"], "main")
        self.assertEqual(manifest["commit"], COMMIT)
        self.assertEqual(manifest["run_id"], "123")
        self.assertEqual([f["name"] for f in manifest["files"]], [n + ".ex5" for n, _k, _s in pub.BINARIES])
        self.assertTrue(all(f["errors"] == 0 and len(f["sha256"]) == 64 for f in manifest["files"]))
        self.assertEqual(len(sums.splitlines()), 4)
        self.assertIn("mgx_manifest.json", names)
        self.assertEqual(manifest["built_at_utc"], "2026-01-01T00:00:03.0000000Z")

    def test_compile_errors_are_refused(self):
        with self.assertRaises(pub.PublishError):
            self.build(errors="2")

    def test_hash_mismatch_is_refused(self):
        with self.assertRaises(pub.PublishError):
            self.build(tamper=True)

    def test_evidence_from_another_commit_is_refused(self):
        with self.assertRaises(pub.PublishError):
            self.build(commit="b" * 40)

    def test_open_execution_lock_in_source_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "mt5/Experts"
            src.mkdir(parents=True)
            (src / "MGX_Risk_Manager.mq5").write_text(
                "#define MGX_EXECUTION_BUILD_ENABLED true\ninput bool InpStartEnabled=false;\ninput bool InpAllowNewEntries=false;\n"
            )
            with self.assertRaises(pub.PublishError):
                self.build(source_root=temp)

    def test_real_source_has_every_lock_closed(self):
        pub.check_safety_locks(ROOT)


class PublishWorkflowTests(unittest.TestCase):
    def test_publish_job_only_runs_on_main_after_g2_passes(self):
        self.assertIn("needs: g2-windows-metaeditor", G2)
        self.assertIn("if: github.ref == 'refs/heads/main'", G2)
        self.assertIn("contents: write", G2)
        self.assertEqual(G2.count("contents: write"), 1)
        self.assertIn("mgx-main-latest", G2)
        self.assertIn('tag="mgx-main-$short"', G2)

    def test_compile_job_stays_read_only(self):
        head = G2.split("publish-main-release:")[0]
        self.assertNotIn("contents: write", head)


class AutoUpdateScriptContractTests(unittest.TestCase):
    def test_verifies_and_gates_before_install(self):
        for needle in (
            '$m.branch -ne "main"',
            "[int]$f.errors -ne 0",
            "Get-Sha256 $dst",
            "$hash -ne $f.sha256",
            "[IO.File]::Replace($staged",
            ".mgxnew",
            "Assert-SafeTarget",
            "FileShare]::None",
            "KeepBackups",
            "no manifest published yet",
        ):
            self.assertIn(needle, UPDATER)

    def test_never_stops_mt5_or_touches_risk_state(self):
        lowered = UPDATER.lower()
        for forbidden in ("stop-process", "taskkill", "kill(", "globalvariable", ".set", "mql5\\files", "remove-item -literalpath $c.target"):
            self.assertNotIn(forbidden, lowered)
        self.assertIn("MGX_RiskState_", UPDATER)  # documented as never touched
        self.assertEqual(UPDATER.count("MGX_RiskState_"), 1)

    def test_only_four_known_ex5_files_are_allowed(self):
        for name, _kind, _src in pub.BINARIES:
            self.assertIn(name + ".ex5", UPDATER)

    def test_script_is_ascii(self):
        UPDATER.encode("ascii")


if __name__ == "__main__":
    unittest.main()
