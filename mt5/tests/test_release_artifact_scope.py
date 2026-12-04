from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
WORKFLOW=(ROOT/".github/workflows/mgx-mt5-ea.yml").read_text(encoding="utf-8")

class ReleaseArtifactScopeTests(unittest.TestCase):
    def test_artifact_packages_only_canonical_mgx_ea(self):
        self.assertIn("mt5/Experts/MGX_Risk_Manager.mq5",WORKFLOW)
        self.assertNotIn("zip -r dist/MGX_MT5_EA_Source.zip mt5",WORKFLOW)
        self.assertNotIn("mt5/Experts/ForexAIHybridScalper.mq5",WORKFLOW)

    def test_legacy_ea_is_not_in_release_copy_commands(self):
        copy_lines=[line for line in WORKFLOW.splitlines() if line.strip().startswith("cp ")]
        self.assertTrue(copy_lines)
        self.assertFalse(any("ForexAIHybridScalper" in line for line in copy_lines))

if __name__=="__main__": unittest.main()
