from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mgx_inventory.py"
SPEC = importlib.util.spec_from_file_location("mgx_inventory", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class InventoryTests(unittest.TestCase):
    def make_repo(self, root: Path) -> None:
        (root / "pkg").mkdir()
        (root / "tests").mkdir()
        (root / "apps" / "control_center").mkdir(parents=True)
        (root / "mt5").mkdir()
        (root / ".git").mkdir()
        (root / "pkg" / "engine.py").write_text(
            "import json\nfrom pathlib import Path\n\ndef public_api(x):\n    return x\n\nclass Engine: pass\n",
            encoding="utf-8",
        )
        (root / "tests" / "test_engine.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8"
        )
        (root / "apps" / "control_center" / "app.py").write_text(
            '@app.get("/health")\ndef health():\n    return {"ok": True}\n',
            encoding="utf-8",
        )
        (root / "mt5" / "sample.mq5").write_text(
            '#include "common.mqh"\nint OnInit() { return 0; }\nvoid OnTick() {}\n',
            encoding="utf-8",
        )
        (root / "mt5" / "common.mqh").write_text("void helper() {}\n", encoding="utf-8")
        (root / "pkg" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
        (root / ".git" / "ignored.py").write_text("secret = True\n", encoding="utf-8")
        (root / "README.md").write_text("# Test\n", encoding="utf-8")

    def test_inventory_is_deterministic_and_non_executing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            first = MODULE.scan(root, "abc123")
            second = MODULE.scan(root, "abc123")
            self.assertEqual(first, second)
            self.assertEqual(first["inventory_status"], "STRUCTURAL_INVENTORY_ONLY")
            self.assertEqual(first["counts"]["python_files"], 4)
            self.assertEqual(first["counts"]["mql5_files"], 2)
            self.assertEqual(first["counts"]["test_files"], 1)
            self.assertEqual(first["counts"]["control_center_routes"], 1)
            paths = [item["path"] for item in first["files"]]
            self.assertNotIn(".git/ignored.py", paths)
            broken = next(item for item in first["files"] if item["path"] == "pkg/broken.py")
            self.assertEqual(broken["parse_status"], "SYNTAX_ERROR")
            mql = next(item for item in first["files"] if item["path"] == "mt5/sample.mq5")
            self.assertEqual(mql["event_handlers"], ["OnInit", "OnTick"])
            self.assertEqual(mql["resolved_includes"], ["mt5/common.mqh"])
            self.assertEqual(first["unassessed_gates"]["strategy_tester"], "UNASSESSED")

    def test_markdown_never_claims_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            report = MODULE.render_markdown(MODULE.scan(root, "deadbeef"))
            self.assertIn("Overall project completion: **UNASSESSED**", report)
            self.assertIn("not MetaEditor compilation", report)


if __name__ == "__main__":
    unittest.main()
