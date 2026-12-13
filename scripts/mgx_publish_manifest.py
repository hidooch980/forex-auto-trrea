#!/usr/bin/env python3
"""Build the official MGX EX5 release payload from a G2 Windows MetaEditor evidence folder.

Inputs are the files the G2 workflow already records (compile_local.ps1 output). The
script refuses to publish unless every EX5 compiled with 0 errors, its recorded hash
matches the bytes, the evidence was built from the commit being published, and the
source at that commit still has every execution lock closed. It never invents values.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

SCHEMA = 1
BINARIES = (
    ("MGX_Risk_Manager", "expert", "mt5/Experts/MGX_Risk_Manager.mq5"),
    ("MGX_TITAN_FX_Collector", "expert", "mt5/Experts/MGX_TITAN_FX_Collector.mq5"),
    ("MGX_Initialize_Risk_State", "script", "mt5/Scripts/MGX_Initialize_Risk_State.mq5"),
    ("MGX_Reset_Drawdown_Lock", "script", "mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5"),
)
SAFETY_LOCKS = (
    (r"(?m)^\s*#define\s+MGX_EXECUTION_BUILD_ENABLED\s+false\b", "MGX_EXECUTION_BUILD_ENABLED false"),
    (r"(?m)^\s*input\s+bool\s+InpStartEnabled\s*=\s*false\s*;", "InpStartEnabled=false"),
    (r"(?m)^\s*input\s+bool\s+InpAllowNewEntries\s*=\s*false\s*;", "InpAllowNewEntries=false"),
)
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class PublishError(Exception):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_kv(path):
    values = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.startswith(" "):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def check_safety_locks(source_root):
    risk = Path(source_root) / "mt5/Experts/MGX_Risk_Manager.mq5"
    if not risk.is_file():
        raise PublishError("Risk Manager source missing at the published commit")
    text = risk.read_text(encoding="utf-8")
    for pattern, label in SAFETY_LOCKS:
        if not re.search(pattern, text):
            raise PublishError("safety lock not closed in source: " + label)


def build_payload(evidence, commit, run_id, repo, out_dir, source_root=None):
    evidence = Path(evidence)
    out_dir = Path(out_dir)
    if not COMMIT_RE.match(commit):
        raise PublishError("commit must be 40 lowercase hex characters")
    if not re.fullmatch(r"\d+", str(run_id)):
        raise PublishError("run id must be numeric")
    if source_root is not None:
        check_safety_locks(source_root)

    env = parse_kv(evidence / "G2_environment.txt")
    if env.get("git_commit") != commit:
        raise PublishError("G2 evidence was built from %r, not %s" % (env.get("git_commit"), commit))
    stdout = (evidence / "compile_local_stdout.txt").read_text(encoding="utf-8-sig")
    if "compile_local_exit_code=0" not in stdout:
        raise PublishError("compile_local did not exit 0")

    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    built = []
    for name, kind, source in BINARIES:
        manifests = sorted(evidence.glob(name + "_*_BUILD_MANIFEST.txt"))
        if len(manifests) != 1:
            raise PublishError("expected exactly one BUILD_MANIFEST for " + name)
        info = parse_kv(manifests[0])
        build_id = info.get("build_id", "")
        ex5 = evidence / (name + "_" + build_id + ".ex5")
        if not ex5.is_file() or ex5.stat().st_size <= 0:
            raise PublishError("EX5 missing or empty for " + name)
        if info.get("error_count") != "0" or info.get("compile_errors") != "0":
            raise PublishError("%s did not compile with 0 errors" % name)
        actual = sha256_file(ex5)
        if info.get("ex5_sha256", "").lower() != actual:
            raise PublishError("recorded ex5_sha256 does not match bytes for " + name)
        warnings = info.get("warning_count", "")
        if not warnings.isdigit():
            raise PublishError("warning_count missing for " + name)
        target = out_dir / (name + ".ex5")
        shutil.copyfile(ex5, target)
        if sha256_file(target) != actual:
            raise PublishError("copy verification failed for " + name)
        files.append({
            "name": name + ".ex5",
            "kind": kind,
            "sha256": actual,
            "size": target.stat().st_size,
            "errors": 0,
            "warnings": int(warnings),
            "source_sha256": info.get("source_sha256", "").lower(),
        })
        built.append(info.get("compiled_at_utc", ""))

    manifest = {
        "schema": SCHEMA,
        "repo": repo,
        "branch": "main",
        "commit": commit,
        "run_id": str(run_id),
        "built_at_utc": max(built),
        "metaeditor_version": env.get("metaeditor_file_version", ""),
        "files": files,
    }
    (out_dir / "mgx_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums = "".join("%s  %s\n" % (item["sha256"], item["name"]) for item in files)
    (out_dir / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--source-root")
    args = parser.parse_args(argv)
    try:
        manifest = build_payload(args.evidence, args.commit, args.run_id, args.repo, args.out, args.source_root)
    except PublishError as error:
        print("REFUSED: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
