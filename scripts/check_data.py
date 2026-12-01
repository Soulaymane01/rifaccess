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
    DataIntegrityError,
    validate_access_table,
    validate_douars_table,
    validate_geo_interim_outputs,
    validate_health_capacity_table,
    validate_official_schools_table,
    validate_site_constraints_table,
    validate_site_douar_matrix,
    verify_raw_integrity,
)
from rifaccess.scaling import TTH_PROVINCES, province_slug  # noqa: E402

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



def _validate_new_province(interim_dir: Path, province: str) -> dict[str, int]:
    """Validate the six Geo datasets delivered for one new TTH province."""
    import pandas as pd

    slug = province_slug(province)
    paths = {
        "access": interim_dir / f"douars_access_{slug}.parquet",
        "candidates": interim_dir / f"candidate_sites_{slug}.parquet",
        "matrix": interim_dir / f"{slug}_site_douar_times.parquet",
        "constraints": interim_dir / f"candidate_sites_constraints_{slug}.csv",
        "schools": interim_dir / f"primary_schools_official_{slug}.csv",
        "school_access": interim_dir / f"douars_access_{slug}_official_schools.parquet",
        "capacity": interim_dir / f"health_facility_capacity_{slug}.csv",
    }
    missing = [str(path) for path in paths.values() if not path.exists()]
    if missing:
        raise DataIntegrityError(f"{province}: missing Geo interim files: {missing}")

    access = pd.read_parquet(paths["access"])
    validate_douars_table(access)
    validate_access_table(access, dataset_name=f"douars_access_{slug}")

    candidates = pd.read_parquet(paths["candidates"])
    if "site_id" not in candidates.columns or candidates["site_id"].isna().any():
        raise DataIntegrityError(f"candidate_sites_{slug}: missing or null site_id.")
    expected_sites = set(candidates["site_id"].astype(str))
    located_douars = set(
        access.loc[access["confidence"].astype(str) != "unlocated", "douar_code"].astype(str)
    )

    matrix = pd.read_parquet(paths["matrix"])
    validate_site_douar_matrix(
        matrix,
        expected_site_ids=expected_sites,
        expected_located_douar_codes=located_douars,
    )

    constraints = pd.read_csv(paths["constraints"], dtype={"commune_code": str, "site_id": str})
    validate_site_constraints_table(constraints, expected_site_ids=expected_sites)

    schools = pd.read_csv(paths["schools"], dtype={"commune_code": str, "school_id": str})
    validate_official_schools_table(schools)

    school_access = pd.read_parquet(paths["school_access"])
    aligned = access[["douar_code", "confidence"]].merge(
        school_access, on="douar_code", how="inner", validate="one_to_one"
    )
    if len(aligned) != len(access):
        raise DataIntegrityError(
            f"douars_access_{slug}_official_schools: douar_code set mismatch vs douars_access_{slug}."
        )
    validate_access_table(
        aligned,
        status_series=aligned["confidence"],
        time_triplets=[
            (
                "time_primary_school_summer_min",
                "time_primary_school_winter_moderate_min",
                "time_primary_school_winter_severe_min",
            )
        ],
        dataset_name=f"douars_access_{slug}_official_schools",
    )

    capacity = pd.read_csv(paths["capacity"], dtype={"commune_code": str, "facility_id": str})
    validate_health_capacity_table(capacity)

    return {
        f"douars_access_{slug}": len(access),
        f"{slug}_site_douar_times": len(matrix),
        f"candidate_sites_constraints_{slug}": len(constraints),
        f"primary_schools_official_{slug}": len(schools),
        f"douars_access_{slug}_official_schools": len(school_access),
        f"health_facility_capacity_{slug}": len(capacity),
    }


def validate_all_tth_interim(interim_dir: Path = ROOT / "data" / "interim",
                             output_dir: Path = ROOT / "output") -> dict[str, int]:
    """Audit the shared layers, Chefchaouen baseline and the seven new provinces."""
    summary = validate_geo_interim_outputs(interim_dir=interim_dir, output_dir=output_dir)
    for province in TTH_PROVINCES:
        if province == "Chefchaouen":
            continue
        summary.update(_validate_new_province(interim_dir, province))
    return summary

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
        "--all-tth",
        action="store_true",
        help="With --verify-interim, audit the shared layers and all 8 provinces (51 datasets).",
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
            if args.all_tth:
                summary = validate_all_tth_interim()
                label = f"all {len(summary)} Geo interim datasets across all 8 provinces"
            else:
                summary = validate_geo_interim_outputs()
                label = "Chefchaouen Geo interim datasets"
            print(f"\nGeo interim read-only audit PASSED ({label}):")
            for dataset, count in summary.items():
                print(f"  OK  {dataset:52s} {count:8d} rows")
        except DataIntegrityError as exc:
            print(f"[ERROR] Geo interim integrity check failed:\n{exc}", file=sys.stderr)
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
