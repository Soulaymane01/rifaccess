#!/usr/bin/env python3
"""Check core raw data files, SHA-256 manifest integrity, and Geo interim schemas."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.integrity import (  # noqa: E402
    TTH_PROVINCE_SLUGS,
    DataIntegrityError,
    province_to_slug,
    validate_geo_interim_outputs,
    verify_raw_integrity,
)

CONFIG = ROOT / "config" / "sources.json"
MANIFEST = ROOT / "data" / "raw" / "MANIFEST.csv"


def human(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _check_core_presence() -> int:
    sources = json.loads(CONFIG.read_text(encoding="utf-8"))["sources"]
    rows = {}
    if MANIFEST.exists():
        with MANIFEST.open(newline="", encoding="utf-8") as f:
            rows = {r["key"]: r for r in csv.DictReader(f)}

    checks = []
    for s in sources:
        if s["tier"] != "core" or not s.get("download", False):
            continue
        if s["kind"] == "dem_tiles":
            from download_data import dem_tiles  # local import to reuse logic

            for tile in dem_tiles(s["bbox"]):
                key = f"{s['key']}_{tile}"
                path = ROOT / s["path_template"].format(tile=tile)
                checks.append((key, path, rows.get(key, {})))
        else:
            checks.append((s["key"], ROOT / s["path"], rows.get(s["key"], {})))

    print(f"{'status':8s} {'size':10s} key / path")
    missing = 0
    total = 0
    for key, path, _row in checks:
        ok = path.exists() and path.stat().st_size > 0
        size = path.stat().st_size if path.exists() else 0
        total += size
        if not ok:
            missing += 1
        print(f"{'OK' if ok else 'MISSING':8s} {human(size):10s} {key:40s} {path.relative_to(ROOT)}")

    print(f"\n{len(checks) - missing}/{len(checks)} files present, {human(total)} total.")
    if missing:
        print("Run: python3 scripts/download_data.py --tier core")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify raw downloads, SHA-256 manifests, and Geo interim integrity."
    )
    parser.add_argument(
        "--verify-sha256",
        action="store_true",
        help="Verify byte sizes and SHA-256 digests against MANIFEST.csv and MANIFEST_LOCAL.csv.",
    )
    parser.add_argument(
        "--verify-interim",
        action="store_true",
        help="Run read-only schema, coordinate bounds, PK, and zero-fallback checks on data/interim/.",
    )
    parser.add_argument(
        "--require-all-core",
        action="store_true",
        help="Fail if any optional entry in MANIFEST.csv is missing from disk.",
    )
    parser.add_argument(
        "--province",
        default=None,
        help="Province name or slug for --verify-interim (default: chefchaouen).",
    )
    parser.add_argument(
        "--all-tth",
        action="store_true",
        help="Validate all 8 TTH provinces in --verify-interim.",
    )
    args = parser.parse_args(argv)

    if not args.verify_sha256 and not args.verify_interim:
        return _check_core_presence()

    exit_code = 0
    if args.verify_sha256:
        try:
            results = verify_raw_integrity(
                ROOT,
                require_all_manifest=args.require_all_core,
            )
            verified = [r for r in results if r["status"] == "VERIFIED"]
            optional_missing = [r for r in results if r["status"] == "MISSING_OPTIONAL"]
            print(f"{'status':16s} {'size':10s} {'key':36s} path")
            for r in results:
                print(
                    f"{str(r['status']):16s} {human(int(r['bytes'])):10s} "
                    f"{str(r['key']):36s} {r['path']}"
                )
            print(
                f"\nSHA-256 raw integrity: {len(verified)} verified, "
                f"{len(optional_missing)} optional not downloaded."
            )
        except DataIntegrityError as exc:
            print(f"[ERROR] Raw integrity check failed:\n{exc}", file=sys.stderr)
            exit_code = 1

    if args.verify_interim:
        try:
            slugs = (
                TTH_PROVINCE_SLUGS
                if args.all_tth
                else ((province_to_slug(args.province),) if args.province else None)
            )
            summary = validate_geo_interim_outputs(slugs=slugs)
            print("\nGeo interim read-only audit PASSED:")
            for dataset, count in summary.items():
                print(f"  OK  {dataset:50s} {count:8d} rows")
        except DataIntegrityError as exc:
            print(f"[ERROR] Geo interim integrity check failed:\n{exc}", file=sys.stderr)
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
