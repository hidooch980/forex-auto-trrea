#!/usr/bin/env python3
"""Build a static, non-executing dependency graph for MGX Python and MQL5 sources."""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

EXCLUDED = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build", ".pytest_cache"}
MQL_INCLUDE = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]', re.M)


def source_files(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".py", ".mq5", ".mqh"}:
            if not (set(path.relative_to(root).parts) & EXCLUDED):
                yield path


def module_name(path: Path, root: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def resolve_python_import(name: str, modules: set[str]) -> str | None:
    candidate = name
    while candidate:
        if candidate in modules:
            return candidate
        candidate = candidate.rpartition(".")[0]
    return None


def scan(root: Path) -> dict[str, Any]:
    root = root.resolve()
    files = list(source_files(root))
    py_modules = {module_name(p, root) for p in files if p.suffix.lower() == ".py"}
    path_by_module = {module_name(p, root): p.relative_to(root).as_posix()
                      for p in files if p.suffix.lower() == ".py"}
    edges: list[dict[str, str]] = []
    diagnostics: list[dict[str, str]] = []

    for path in files:
        source_path = path.relative_to(root).as_posix()
        if path.suffix.lower() == ".py":
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=source_path)
            except (OSError, UnicodeError, SyntaxError) as exc:
                diagnostics.append({"path": source_path, "status": "PARSE_OR_READ_ERROR",
                                    "detail": type(exc).__name__})
                continue
            current = module_name(path, root)
            is_package = path.name == "__init__.py"
            package_parts = current.split(".") if is_package and current else current.split(".")[:-1]
            for node in ast.walk(tree):
                targets: list[str] = []
                if isinstance(node, ast.Import):
                    targets.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        keep = len(package_parts) - node.level + 1
                        if keep < 0:
                            diagnostics.append({"path": source_path, "status": "RELATIVE_IMPORT_ESCAPES_ROOT",
                                                "detail": f"line {node.lineno}"})
                            continue
                        base = package_parts[:keep]
                    else:
                        base = []
                    if node.module:
                        base += node.module.split(".")
                    base_name = ".".join(part for part in base if part)
                    if base_name:
                        targets.append(base_name)
                    for alias in node.names:
                        if alias.name != "*":
                            submodule = ".".join(x for x in (base_name, alias.name) if x)
                            if submodule in py_modules:
                                targets.append(submodule)
                for target in sorted(set(targets)):
                    resolved = resolve_python_import(target, py_modules)
                    edges.append({
                        "source": source_path, "kind": "PYTHON_IMPORT",
                        "target": path_by_module.get(resolved, target),
                        "import_name": target,
                        "resolution": "LOCAL_RESOLVED" if resolved else "NOT_LOCAL_OR_UNRESOLVED",
                    })
        else:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                diagnostics.append({"path": source_path, "status": "READ_ERROR",
                                    "detail": type(exc).__name__})
                continue
            for include in sorted(set(MQL_INCLUDE.findall(text))):
                candidates = [(path.parent / include), (root / include)]
                match = next((candidate for candidate in candidates if candidate.is_file()
                              and not (set(candidate.relative_to(root).parts) & EXCLUDED)), None)
                edges.append({
                    "source": source_path, "kind": "MQL_INCLUDE",
                    "target": match.relative_to(root).as_posix() if match else include,
                    "import_name": include,
                    "resolution": "LOCAL_RESOLVED" if match else "NOT_LOCAL_OR_PLATFORM_INCLUDE",
                })

    edges.sort(key=lambda e: (e["source"], e["kind"], e["import_name"], e["target"]))
    diagnostics.sort(key=lambda d: (d["path"], d["status"], d["detail"]))
    resolved = sum(e["resolution"] == "LOCAL_RESOLVED" for e in edges)
    unresolved = len(edges) - resolved
    return {
        "schema_version": 1,
        "status": "STATIC_DEPENDENCY_GRAPH_ONLY",
        "execution_performed": False,
        "counts": {
            "python_modules": len(py_modules),
            "dependency_edges": len(edges),
            "local_resolved_edges": resolved,
            "not_local_or_unresolved_edges": unresolved,
            "diagnostics": len(diagnostics),
        },
        "resolution_semantics": {
            "LOCAL_RESOLVED": "A repository-local Python module or MQL include was found.",
            "NOT_LOCAL_OR_UNRESOLVED": "May be standard library, third-party, platform include, or unresolved; not classified further.",
        },
        "edges": edges,
        "diagnostics": diagnostics,
        "limitations": [
            "Static AST/text analysis only; no source is imported or executed.",
            "Dynamic imports, runtime path mutation, plugin loading and generated modules are not resolved.",
            "A local import edge does not prove that the dependency is used correctly or that integration works.",
            "Unresolved/non-local edges are deliberately not labelled as missing dependencies.",
            "MQL5 angle-bracket platform includes may be external to this repository.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    data = scan(args.root)
    result = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")
        print(json.dumps({"status": data["status"], "counts": data["counts"]}, ensure_ascii=False))
    else:
        print(result, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
