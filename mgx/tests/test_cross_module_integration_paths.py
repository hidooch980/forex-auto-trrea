from __future__ import annotations

import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _function_calls(path: str, owner: str | None, function: str) -> tuple[str, ...]:
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    scope = tree.body
    if owner:
        cls = next(
            node for node in scope
            if isinstance(node, ast.ClassDef) and node.name == owner
        )
        scope = cls.body
    target = next(
        node for node in scope
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function
    )
    calls = []
    for node in ast.walk(target):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            calls.append((node.lineno, node.col_offset, func.id))
        elif isinstance(func, ast.Attribute):
            calls.append((node.lineno, node.col_offset, func.attr))
    return tuple(name for _, _, name in sorted(calls))


class MGXCrossModuleCallPathTests(unittest.TestCase):
    """Static source-call checks; these are not runtime or broker acceptance tests."""

    def test_provider_batch_is_validated_before_phase3_append(self):
        calls = _function_calls("mgx/integrated_store.py", "MGXIntegratedStore", "ingest_provider_batch")
        self.assertLess(calls.index("validate_provider_batch"), calls.index("append"))

    def test_persisted_records_are_loaded_before_gfimac_fusion(self):
        calls = _function_calls(
            "mgx/integrated_store.py", "MGXIntegratedStore",
            "fuse_persisted_gfimac_evidence",
        )
        self.assertLess(calls.index("load_provider_records"), calls.index("fuse_evidence"))

    def test_technical_intake_uses_persisted_snapshot_and_hypothesis_generators(self):
        calls = _function_calls(
            "mgx/technical_research_pipeline.py", None,
            "discover_persisted_structure_hypotheses",
        )
        self.assertIn("build_persisted_evidence_snapshot", calls)
        self.assertIn("generate_structure_hypotheses", calls)
        self.assertIn("generate_structural_hypotheses_from_snapshot", calls)

    def test_financial_gate_scans_and_requires_strategy_and_council_reports(self):
        calls = _function_calls(
            "mgx/integrated_store.py", "MGXIntegratedStore",
            "evaluate_research_pipeline",
        )
        self.assertIn("scan_opportunities", calls)
        self.assertIn("evaluate_research_pipeline", calls)

    def test_account_research_path_reaches_fail_closed_research_gate(self):
        calls = _function_calls(
            "mgx/integrated_store.py", "MGXIntegratedStore",
            "evaluate_account_research_pipeline",
        )
        self.assertIn("evaluate_research_pipeline", calls)
        self.assertIn("gfimac_snapshot_details", calls)


if __name__ == "__main__":
    unittest.main()
