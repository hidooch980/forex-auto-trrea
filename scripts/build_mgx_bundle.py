"""Package operator-produced MT5 EX5 artifacts with MGX contracts and docs.

This script never invokes MetaEditor, compiles MQL5, creates EX5 files, or
connects to a terminal/broker. An absent EX5 set is reported as "G2 NOT RUN".
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


BUNDLE_DOCS = (
    "mgx_system.toml",
    "pyproject.toml",
    "mt5/docs/MGX_EA_DATA_CONTRACT.md",
    "docs/MGX_UNIFIED_ARCHITECTURE.md",
    "mt5/docs/G2_WINDOWS_METAEDITOR_OPERATOR.md",
    "mt5/docs/RELEASE_GATES.md",
    "docs/MGX_SHARED_CONTRACT_REGISTRY.md",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_commit(repository_root: Path, commit: str | None) -> str:
    if commit is None:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repository_root, text=True
        ).strip()
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit):
        raise ValueError("commit must be a 7..40 character hexadecimal git revision")
    return commit.lower()


def build_bundle(
    *,
    repository_root: str | Path,
    source_dist: str | Path,
    output_root: str | Path,
    commit: str,
) -> dict[str, Any]:
    root = Path(repository_root).resolve()
    source = Path(source_dist).resolve()
    out_root = Path(output_root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"repository root not found: {root}")
    if not source.is_dir():
        source.mkdir(parents=True, exist_ok=True)
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit):
        raise ValueError("commit must be a 7..40 character hexadecimal git revision")

    bundle = out_root / f"mgx_bundle_{commit.lower()}"
    if bundle.exists():
        raise FileExistsError(f"refusing to overwrite existing bundle: {bundle}")
    bundle.mkdir(parents=True)

    ex5_files = sorted(
        p for p in source.rglob("*")
        if p.is_file() and p.suffix.lower() == ".ex5"
        and bundle not in p.parents
    )
    manifest_files = sorted(
        p for p in source.rglob("*")
        if p.is_file() and p.name.endswith("_BUILD_MANIFEST.txt")
        and bundle not in p.parents
    )

    artifact_root = bundle / "artifacts"
    copied_ex5: list[Path] = []
    copied_manifests: list[Path] = []
    for path in ex5_files:
        destination = artifact_root / "ex5" / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        copied_ex5.append(destination)
    for path in manifest_files:
        destination = artifact_root / "manifests" / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        copied_manifests.append(destination)

    copied_docs: list[Path] = []
    for relative in BUNDLE_DOCS:
        path = root / relative
        if path.is_file():
            destination = bundle / "project" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            copied_docs.append(destination)

    contract_dir = root / "mgx" / "contracts"
    if contract_dir.is_dir():
        contract_files = sorted(contract_dir.glob("*.schema.json"))
        registry_file = contract_dir / "registry.json"
        if registry_file.is_file():
            contract_files.append(registry_file)
        for path in contract_files:
            destination = bundle / "project" / "mgx" / "contracts" / path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            copied_docs.append(destination)

    if not copied_ex5:
        status = "G2 NOT RUN\nNo operator-produced EX5 files were found in the selected dist directory.\n"
    elif len(copied_ex5) != 4 or len(copied_manifests) < 4:
        status = (
            "G2 NOT VERIFIED\n"
            f"Found {len(copied_ex5)} EX5 file(s) and {len(copied_manifests)} manifest(s); "
            "the four-source G2 evidence set is incomplete.\n"
        )
    else:
        status = (
            "EX5 ARTIFACTS COLLECTED — G2 REVIEW REQUIRED\n"
            "This packaging script does not validate MetaEditor logs, warnings, source identity, "
            "or terminal behavior and never marks G2 as passed.\n"
        )
    (bundle / "G2_STATUS.txt").write_text(status, encoding="utf-8")

    checksum_path = bundle / "SHA256SUMS"
    entries = []
    for path in sorted(p for p in bundle.rglob("*") if p.is_file() and p != checksum_path):
        entries.append(f"{sha256_file(path)}  {path.relative_to(bundle).as_posix()}")
    checksum_path.write_text("\n".join(entries) + ("\n" if entries else ""), encoding="utf-8")

    return {
        "bundle": bundle,
        "ex5_count": len(copied_ex5),
        "manifest_count": len(copied_manifests),
        "document_count": len(copied_docs),
        "status": status.splitlines()[0],
        "sha256sums": checksum_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", help="source commit; defaults to git rev-parse HEAD")
    parser.add_argument("--repository-root", default=".")
    parser.add_argument("--source-dist", default="dist", help="operator-produced EX5/manifest directory")
    parser.add_argument("--output-root", default="dist")
    args = parser.parse_args()
    root = Path(args.repository_root).resolve()
    commit = _resolve_commit(root, args.commit)
    result = build_bundle(
        repository_root=root,
        source_dist=root / args.source_dist,
        output_root=root / args.output_root,
        commit=commit,
    )
    print(f"Bundle: {result['bundle']}")
    print(f"EX5: {result['ex5_count']}; manifests: {result['manifest_count']}")
    print(result["status"])
    print(f"SHA256SUMS: {result['sha256sums']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
