from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mgx_dependency_graph.py"
SPEC = importlib.util.spec_from_file_location("mgx_dependency_graph", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class DependencyGraphTests(unittest.TestCase):
    def test_resolves_local_python_and_mql_edges_without_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            (root / "mt5").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "core.py").write_text("class Engine: pass\n", encoding="utf-8")
            (root / "pkg" / "feature.py").write_text(
                "from .core import Engine\nimport pkg.core\nimport requests\n"
                "raise RuntimeError('must never execute')\n", encoding="utf-8"
            )
            (root / "mt5" / "common.mqh").write_text("void helper() {}\n", encoding="utf-8")
            (root / "mt5" / "main.mq5").write_text(
                '#include "common.mqh"\n#include <Trade/Trade.mqh>\n', encoding="utf-8"
            )

            result = MODULE.scan(root)
            edges = result["edges"]
            local = [e for e in edges if e["resolution"] == "LOCAL_RESOLVED"]
            self.assertTrue(any(e["source"] == "pkg/feature.py" and
                                e["target"] == "pkg/core.py" and
                                e["kind"] == "PYTHON_IMPORT" for e in local))
            self.assertTrue(any(e["source"] == "mt5/main.mq5" and
                                e["target"] == "mt5/common.mqh" and
                                e["kind"] == "MQL_INCLUDE" for e in local))
            self.assertTrue(any(e["import_name"] == "requests" and
                                e["resolution"] == "EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING" for e in edges))
            self.assertFalse(result["execution_performed"])
            self.assertEqual(result, MODULE.scan(root))


    def test_classifies_stdlib_declared_and_unproven_imports(self):
        self.assertEqual(MODULE.classify_import("json", set()), "PYTHON_STDLIB")
        self.assertEqual(MODULE.classify_import("sklearn.model_selection", {"scikit-learn"}),
                         "THIRD_PARTY_DECLARED_IN_REQUIREMENTS")
        self.assertEqual(MODULE.classify_import("vendor_sdk.client", set()),
                         "EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING")

    def test_reads_requirement_names_and_continuations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = [
                "numpy==2.0 " + chr(92),
                "    --hash=sha256:abc",
                "scikit-learn>=1.4",
            ]
            (root / "requirements-ci.txt").write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
            names, sources = MODULE.declared_requirement_names(root)
            self.assertEqual(names, {"numpy", "scikit-learn"})
            self.assertEqual(sources, ["requirements-ci.txt"])

    def test_relative_import_escape_is_reported_not_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "module.py").write_text("from ..outside import value\n", encoding="utf-8")
            result = MODULE.scan(root)
            self.assertEqual(result["counts"]["diagnostics"], 1)
            self.assertEqual(result["diagnostics"][0]["status"], "RELATIVE_IMPORT_ESCAPES_ROOT")


if __name__ == "__main__":
    unittest.main()
