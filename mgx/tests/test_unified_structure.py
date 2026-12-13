from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class UnifiedMgxStructureTests(unittest.TestCase):
    def test_legacy_modules_directory_is_absent(self):
        self.assertFalse((ROOT / "modules").exists())

    def test_all_legacy_module_packages_are_inside_mgx(self):
        expected = {
            "agent_contracts", "analytics", "broker_directory", "cognitive_cells",
            "data_pipeline", "ensemble_ai", "erp_api", "ftmo_compliance",
            "market_data_quality", "news_ai", "performance_memory",
            "portfolio_risk_guard", "risk_behavior_guard", "risk_state_store",
            "smart_exit", "xauusd_phantom",
        }
        actual = {p.name for p in (ROOT / "mgx").iterdir() if p.is_dir()}
        self.assertTrue(expected.issubset(actual))

    def test_no_python_imports_reference_removed_modules_namespace(self):
        pattern = re.compile(r"^\s*(?:from\s+modules(?:\.|\s)|import\s+modules(?:\.|\s|$))", re.MULTILINE)
        violations = []
        for path in ROOT.rglob("*.py"):
            if any(part in {".git", ".venv", "__pycache__"} for part in path.parts):
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if pattern.search(source):
                violations.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(violations, [], f"stale modules namespace imports: {violations}")


if __name__ == "__main__":
    unittest.main()
