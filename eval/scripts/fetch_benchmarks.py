#!/usr/bin/env python3
"""On-demand fetcher for external third-party benchmarks listed in eval/benchmarks.json.

Examples:
  python3 eval/scripts/fetch_benchmarks.py --list
  python3 eval/scripts/fetch_benchmarks.py enterprise-rag-bench multihop-rag
  python3 eval/scripts/fetch_benchmarks.py domainrag --accept-restricted
  PRIMORDIAL_OCEAN_BENCHMARKS_DIR=/path/to/dir python3 eval/scripts/fetch_benchmarks.py --list
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import BENCHMARKS_ROOT, DATA_ROOT

MANIFEST_PATH = DATA_ROOT / "eval" / "benchmarks.json"


def load_manifest() -> list[dict]:
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return data["benchmarks"]


def print_table(items: list[dict], target_root: Path) -> None:
    print(f"Benchmarks root: {target_root}\n")
    print(f"{'ID':<22} {'STATUS':<10} {'LICENSE':<22} {'SIZE':<26} PINNED COMMIT")
    print("-" * 105)
    for b in items:
        dest = target_root / b["dirName"]
        status = "installed" if dest.exists() else "missing"
        commit = (b.get("commit") or "manual")[:12]
        print(f"{b['id']:<22} {status:<10} {b['license'][:21]:<22} {b['estimatedSize'][:25]:<26} {commit}")


def fetch_one(b: dict, target_root: Path, accept_restricted: bool) -> bool:
    if b.get("nonCommercial") and not accept_restricted:
        print(
            f"[SKIP] {b['id']} has restricted/unspecified license ({b['license']}). "
            f"Re-run with --accept-restricted after reviewing {b['url']}.",
            file=sys.stderr,
        )
        return False

    dest = target_root / b["dirName"]
    kind = b["kind"]

    if kind == "manual":
        dest.mkdir(parents=True, exist_ok=True)
        print(f"[MANUAL] {b['id']}: please download manually from {b['url']}")
        print(f"         Target directory: {dest}")
        print(f"         Note: {b['notes']}")
        return True

    if kind == "git-lfs" and shutil.which("git-lfs") is None:
        print(f"[WARN] {b['id']} uses Git LFS, but 'git-lfs' was not found in PATH. Large files may be pointer stubs.")

    target_root.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        print(f"[EXISTS] {b['id']} already present at {dest}; verifying pinned commit...")
    else:
        print(f"[CLONE] {b['id']} ({b['license']}, {b['estimatedSize']}) -> {dest}")
        subprocess.run(["git", "clone", b["url"], str(dest)], check=True)

    commit = b.get("commit")
    if commit:
        current = subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
        if current != commit:
            print(f"[CHECKOUT] {b['id']} -> {commit[:12]}")
            subprocess.run(["git", "-C", str(dest), "fetch", "--all", "--tags"], check=True)
            subprocess.run(["git", "-C", str(dest), "checkout", commit], check=True)
        else:
            print(f"[OK] {b['id']} pinned at {commit[:12]}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch external benchmarks into PRIMORDIAL_OCEAN_BENCHMARKS_DIR.")
    parser.add_argument("ids", nargs="*", help="Benchmark IDs to fetch (see --list)")
    parser.add_argument("--list", action="store_true", help="List available benchmarks and local install status")
    parser.add_argument("--all", action="store_true", help="Fetch all benchmarks listed in eval/benchmarks.json")
    parser.add_argument(
        "--accept-restricted",
        action="store_true",
        help="Acknowledge upstream non-commercial or unspecified licenses (e.g., DomainRAG CC BY-NC-SA 4.0)",
    )
    parser.add_argument("--dest", default=None, help="Override destination root (defaults to PRIMORDIAL_OCEAN_BENCHMARKS_DIR)")
    args = parser.parse_args()

    items = load_manifest()
    by_id = {b["id"]: b for b in items}
    target_root = Path(args.dest).expanduser().resolve() if args.dest else BENCHMARKS_ROOT

    if args.list or (not args.ids and not args.all):
        print_table(items, target_root)
        return 0

    selected = items if args.all else []
    if not args.all:
        unknown = [i for i in args.ids if i not in by_id]
        if unknown:
            print(f"Unknown benchmark id(s): {', '.join(unknown)}. Run --list to view valid IDs.", file=sys.stderr)
            return 2
        selected = [by_id[i] for i in args.ids]

    ok = True
    for b in selected:
        ok = fetch_one(b, target_root, args.accept_restricted) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
