#!/usr/bin/env python3
"""Build a deterministic, non-executing inventory of an MGX repository.

Only the Python standard library is used. Source files are parsed as text/AST;
nothing from the target repository is imported or executed.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

EXCLUDED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build", ".pytest_cache"}
SOURCE_SUFFIXES = {".py", ".mq5", ".mqh"}
DOC_SUFFIXES = {".md", ".rst", ".txt"}
TEST_NAME = re.compile(r"(^|/)(tests?)(/|$)|(^|/)test_[^/]*\.py$")
MQL_FUNCTION = re.compile(r"^\s*(?:void|bool|int|long|double|string|datetime|color|ENUM_[A-Z0-9_]+|[A-Za-z_][A-Za-z0-9_<>]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.M)
MQL_INCLUDE = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]', re.M)
ROUTE = re.compile(r'@(?:app|router)\.(get|post|put|patch|delete)\(\s*["\']([^"\']+)["\']', re.I)


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & EXCLUDED_DIRS:
            continue
        if path.name.startswith(".") and path.suffix not in DOC_SUFFIXES:
            continue
        yield path


def parse_python(path: Path, root: Path) -> dict[str, Any]:
    item: dict[str, Any] = {"path": rel(path, root), "kind": "python", "symbols": [], "imports": [], "parse_status": "OK"}
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        item["parse_status"] = "READ_ERROR"
        item["error"] = type(exc).__name__
        return item
    try:
        tree = ast.parse(source, filename=item["path"])
    except SyntaxError as exc:
        item["parse_status"] = "SYNTAX_ERROR"
        item["error"] = {"line": exc.lineno, "message": exc.msg}
        return item
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            item["symbols"].append({"name": node.name, "kind": type(node).__name__, "line": node.lineno})
        elif isinstance(node, ast.Import):
            item["imports"].extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            item["imports"].append("." * node.level + (node.module or ""))
    item["symbols"].sort(key=lambda x: (x["line"], x["name"]))
    item["imports"] = sorted(set(item["imports"]))
    return item


def scan(root: Path, source_commit: str = "UNSPECIFIED") -> dict[str, Any]:
    root = root.resolve()
    files = list(iter_files(root))
    entries: list[dict[str, Any]] = []
    docs: list[str] = []
    tests: list[dict[str, Any]] = []
    route_records: list[dict[str, str]] = []
    all_paths = {rel(p, root) for p in files}

    for path in files:
        p = rel(path, root)
        suffix = path.suffix.lower()
        if suffix in DOC_SUFFIXES:
            docs.append(p)
        if suffix == ".py":
            entry = parse_python(path, root)
            entries.append(entry)
            if TEST_NAME.search(p):
                tests.append({"path": p, "test_functions": [s["name"] for s in entry["symbols"] if s["kind"] in {"FunctionDef", "AsyncFunctionDef"} and s["name"].startswith("test_")], "parse_status": entry["parse_status"]})
            if p.startswith("apps/control_center/"):
                try:
                    source = path.read_text(encoding="utf-8")
                    for method, route in ROUTE.findall(source):
                        route_records.append({"file": p, "method": method.upper(), "path": route})
                except (OSError, UnicodeError):
                    pass
        elif suffix in {".mq5", ".mqh"}:
            try:
                source = path.read_text(encoding="utf-8")
                entries.append({
                    "path": p, "kind": "mql5",
                    "functions": sorted(set(MQL_FUNCTION.findall(source))),
                    "includes": sorted(set(MQL_INCLUDE.findall(source))),
                    "event_handlers": sorted(set(MQL_FUNCTION.findall(source)) & {"OnInit", "OnDeinit", "OnTick", "OnTimer", "OnTrade", "OnTradeTransaction", "OnBookEvent", "OnChartEvent"}),
                    "parse_status": "TEXT_SCAN_ONLY"
                })
            except (OSError, UnicodeError):
                entries.append({"path": p, "kind": "mql5", "parse_status": "READ_ERROR"})

    # Resolve only literal repository-local MQL includes; Python imports remain
    # symbolic because package resolution can depend on runtime configuration.
    for entry in entries:
        if entry.get("kind") == "mql5":
            source_dir = Path(entry["path"]).parent
            entry["resolved_includes"] = sorted(
                (source_dir / inc).as_posix() for inc in entry.get("includes", [])
                if (source_dir / inc).as_posix() in all_paths
            )

    entries.sort(key=lambda x: x["path"])
    tests.sort(key=lambda x: x["path"])
    docs.sort()
    route_records.sort(key=lambda x: (x["file"], x["method"], x["path"]))
    py_count = sum(e["kind"] == "python" for e in entries)
    mql_count = sum(e["kind"] == "mql5" for e in entries)
    return {
        "schema_version": 1,
        "inventory_status": "STRUCTURAL_INVENTORY_ONLY",
        "source_commit": source_commit,
        "root": ".",
        "counts": {
            "files_scanned": len(files), "python_files": py_count,
            "mql5_files": mql_count, "test_files": len(tests),
            "documentation_files": len(docs), "control_center_routes": len(route_records)
        },
        "coverage_limits": [
            "Static inventory only; source is never imported or executed.",
            "Python imports are listed symbolically and are not proof of runtime dependency.",
            "MQL5 is text-scanned only; this is not MetaEditor compilation.",
            "Route detection covers literal FastAPI-style app/router decorators only.",
            "Test discovery is structural; tests are not executed by this command.",
            "Functional completion, correctness, security, profitability and operational readiness remain UNASSESSED."
        ],
        "files": entries,
        "tests": tests,
        "documentation": docs,
        "control_center_routes": route_records,
        "unassessed_gates": {
            "functional_correctness": "UNASSESSED",
            "integration": "UNASSESSED",
            "metaeditor_compile": "UNASSESSED",
            "mt5_terminal": "UNASSESSED",
            "strategy_tester": "UNASSESSED",
            "broker_demo": "UNASSESSED",
            "production_readiness": "UNASSESSED"
        }
    }


def render_markdown(data: dict[str, Any]) -> str:
    c = data["counts"]
    lines = [
        "# MGX Structural Inventory",
        "",
        f"- Source commit: `{data['source_commit']}`",
        f"- Inventory status: **{data['inventory_status']}**",
        "- Overall project completion: **UNASSESSED** (this inventory does not calculate a completion percentage).",
        "",
        "## Repository counts",
        "",
        "| Measure | Count |",
        "|---|---:|",
    ]
    lines.extend(f"| {k.replace('_', ' ').title()} | {v} |" for k, v in c.items())
    lines += ["", "## Explicit limits", ""]
    lines.extend(f"- {limit}" for limit in data["coverage_limits"])
    lines += ["", "## Unassessed external and quality gates", ""]
    lines.extend(f"- {k}: **{v}**" for k, v in data["unassessed_gates"].items())
    lines += ["", "## Reproducibility", "", "Run from the repository root:", "", "```bash",
              "python scripts/mgx_inventory.py --source-commit <commit-sha> --json-out build/mgx-inventory.json --markdown-out build/MGX_INVENTORY.md",
              "```", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--source-commit", default="UNSPECIFIED")
    parser.add_argument("--json-out", type=Path, default=Path("build/mgx-inventory.json"))
    parser.add_argument("--markdown-out", type=Path, default=Path("build/MGX_INVENTORY.md"))
    args = parser.parse_args()
    data = scan(args.root, args.source_commit)
    for output, content in ((args.json_out, json.dumps(data, ensure_ascii=False, indent=2) + "\n"),
                            (args.markdown_out, render_markdown(data))):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
    print(json.dumps({"counts": data["counts"], "inventory_status": data["inventory_status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
