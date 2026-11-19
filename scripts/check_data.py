#!/usr/bin/env python3
"""Check that the core data files exist and have a plausible size."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "sources.json"
MANIFEST = ROOT / "data" / "raw" / "MANIFEST.csv"


def human(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def main() -> int:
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
    for key, path, row in checks:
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


if __name__ == "__main__":
    sys.exit(main())
