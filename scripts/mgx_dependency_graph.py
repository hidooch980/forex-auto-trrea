#!/usr/bin/env python3
"""Build a static, non-executing dependency graph for MGX Python and MQL5 sources."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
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



PACKAGE_IMPORT_ALIASES = {
    "PIL": "pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
}
REQUIREMENT_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")


def declared_requirement_names(root: Path) -> tuple[set[str], list[str]]:
    names: set[str] = set()
    sources: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.lower() not in {"requirements.txt", "requirements-ci.txt", "requirements-dev.txt"}:
            continue
        if set(path.relative_to(root).parts) & EXCLUDED:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        sources.append(path.relative_to(root).as_posix())
        continuation = ""
        for raw in content.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            continuation += " " + line.rstrip(chr(92)).strip()
            if line.endswith(chr(92)):
                continue
            match = REQUIREMENT_NAME.match(continuation)
            if match:
                names.add(re.sub(r"[-_.]+", "-", match.group(1)).lower())
            continuation = ""
        if continuation:
            match = REQUIREMENT_NAME.match(continuation)
            if match:
                names.add(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    return names, sources


def classify_import(import_name: str, declared: set[str]) -> str:
    top = import_name.split(".", 1)[0]
    if top in sys.stdlib_module_names:
        return "PYTHON_STDLIB"
    package = PACKAGE_IMPORT_ALIASES.get(top, top)
    normalized = re.sub(r"[-_.]+", "-", package).lower()
    if normalized in declared:
        return "THIRD_PARTY_DECLARED_IN_REQUIREMENTS"
    return "EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING"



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
                        "resolution": "LOCAL_RESOLVED" if resolved else classify_import(target, declared),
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
    unresolved = sum(e["resolution"] in {"EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING", "NOT_LOCAL_OR_PLATFORM_INCLUDE"} for e in edges)
    return {
        "schema_version": 1,
        "status": "STATIC_DEPENDENCY_GRAPH_ONLY",
        "execution_performed": False,
        "counts": {
            "python_modules": len(py_modules),
            "dependency_edges": len(edges),
            "local_resolved_edges": resolved,
            "python_stdlib_edges": sum(e["resolution"] == "PYTHON_STDLIB" for e in edges),
            "declared_third_party_edges": sum(e["resolution"] == "THIRD_PARTY_DECLARED_IN_REQUIREMENTS" for e in edges),
            "external_or_undeclared_edges": sum(e["resolution"] == "EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING" for e in edges),
            "external_or_unresolved_edges": unresolved,
            "diagnostics": len(diagnostics),
        },
        "resolution_semantics": {
            "LOCAL_RESOLVED": "A repository-local Python module or MQL include was found.",
            "PYTHON_STDLIB": "Import root is listed by the Python runtime standard-library module set.",
            "THIRD_PARTY_DECLARED_IN_REQUIREMENTS": "Import root matches a package name in a repository requirements file; scope/installation is not proven.",
            "EXTERNAL_OR_UNDECLARED_NOT_PROVEN_MISSING": "Not local, standard-library, or matched to scanned requirements; may still be optional, dynamically supplied, or platform-provided.",
            "NOT_LOCAL_OR_PLATFORM_INCLUDE": "MQL include was not found in the repository; may be supplied by MetaTrader or another build environment.",
        },
        "edges": edges,
        "requirements_files_scanned": requirement_sources,
        "declared_requirement_names": sorted(declared),
        "diagnostics": diagnostics,
        "limitations": [
            "Static AST/text analysis only; no source is imported or executed.",
            "Dynamic imports, runtime path mutation, plugin loading and generated modules are not resolved.",
            "A local import edge does not prove that the dependency is used correctly or that integration works.",
            "Imports not matched to local modules, stdlib, or requirements are not labelled as missing dependencies.",
            "Requirements declarations are not mapped to per-module installation scopes or extras.",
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
