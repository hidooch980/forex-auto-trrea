from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
CI = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
REQUIREMENTS = (ROOT / "requirements-ci.txt").read_text(encoding="utf-8")


class SupplyChainWorkflowTests(unittest.TestCase):
    def test_python_ci_dependencies_are_exactly_pinned_and_hash_locked(self):
        entries = [
            line.strip()
            for line in REQUIREMENTS.splitlines()
            if "==" in line and not line.lstrip().startswith("#")
        ]
        hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", REQUIREMENTS)
        self.assertEqual(len(entries), 20)
        self.assertEqual(len(hashes), len(entries))
        self.assertIn("--require-hashes", CI)
        self.assertIn("--only-binary=:all:", CI)

    def test_ci_verifies_wheelhouse_matches_committed_lock_before_install(self):
        self.assertIn("pip download --only-binary=:all: --require-hashes", CI)
        self.assertIn("scripts/generate_ci_hash_lock.py", CI)
        self.assertIn("diff -u requirements-ci.txt", CI)
        self.assertIn("pip install --only-binary=:all: --require-hashes", CI)

    def test_hash_lock_generator_emits_sha256_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            wheel = Path(temp) / "sample_pkg-1.2.3-py3-none-any.whl"
            wheel.write_bytes(b"test-wheel-content")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "generate_ci_hash_lock.py"), temp],
                check=True,
                capture_output=True,
                text=True,
            )
        self.assertIn("sample-pkg==1.2.3", result.stdout)
        self.assertRegex(result.stdout, r"--hash=sha256:[0-9a-f]{64}")

    def test_every_workflow_action_uses_an_immutable_full_commit_sha(self):
        uses_pattern = re.compile(r"^\s*-?\s*uses:\s*([^\s]+)", re.MULTILINE)
        found = []
        for path in sorted(WORKFLOWS.glob('*.yml')):
            source = path.read_text(encoding="utf-8")
            for action in uses_pattern.findall(source):
                found.append((path.name, action))
                self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")
        self.assertTrue(found)

    def test_checkout_credentials_are_never_persisted(self):
        for path in sorted(WORKFLOWS.glob('*.yml')):
            source = path.read_text(encoding="utf-8")
            if "actions/checkout@" in source:
                self.assertNotIn("persist-credentials: true", source)
                self.assertIn("persist-credentials: false", source)

    def test_no_pull_request_target_workflow_is_present(self):
        for path in sorted(WORKFLOWS.glob('*.yml')):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("pull_request_target:", source)


if __name__ == "__main__":
    unittest.main()
