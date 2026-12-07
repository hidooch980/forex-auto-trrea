from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
CI = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
REQUIREMENTS = (ROOT / "requirements-ci.txt").read_text(encoding="utf-8")


class SupplyChainWorkflowTests(unittest.TestCase):
    def test_python_ci_dependencies_are_exactly_version_pinned(self):
        entries = [
            line.strip()
            for line in REQUIREMENTS.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertTrue(entries)
        for entry in entries:
            self.assertRegex(entry, r"^[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+$")
        self.assertIn("--requirement requirements-ci.txt", CI)
        self.assertIn("--only-binary=:all:", CI)

    def test_every_workflow_action_uses_an_immutable_full_commit_sha(self):
        uses_pattern = re.compile(r"^\s*-?\s*uses:\s*([^\s]+)", re.MULTILINE)
        found = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            for action in uses_pattern.findall(source):
                found.append((path.name, action))
                self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")
        self.assertTrue(found)

    def test_checkout_credentials_are_never_persisted(self):
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            if "actions/checkout@" in source:
                self.assertNotIn("persist-credentials: true", source)
                self.assertIn("persist-credentials: false", source)

    def test_no_pull_request_target_workflow_is_present(self):
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("pull_request_target:", source)


if __name__ == "__main__":
    unittest.main()
