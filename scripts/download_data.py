#!/usr/bin/env python3
"""Download the RifAccess data manifest.

Examples
--------
    python3 scripts/download_data.py --list
    python3 scripts/download_data.py --tier core --dry-run
    python3 scripts/download_data.py --tier core
    python3 scripts/download_data.py --only hcp_douars,osm_maroc_pbf
    python3 scripts/download_data.py --only dem

The script writes `data/raw/MANIFEST.csv` with the size, SHA-256, licence
and status of every file. Existing files are skipped unless `--force` is used.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "sources.json"
MANIFEST = ROOT / "data" / "raw" / "MANIFEST.csv"
UA = {"User-Agent": "RifAccess/0.1 (Datathon Data-Territoires 2026)"}
MANIFEST_COLS = [
    "key", "name", "tier", "url", "path", "bytes", "sha256",
    "status", "license", "downloaded_at", "note",
]


def human(n: int | None) -> str:
    if not n:
        return "?"
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PB"


def load_sources() -> list[dict]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))["sources"]


def head_size(url: str) -> int | None:
    if not url or url.startswith("s3://"):
        return None
    try:
        r = requests.head(url, headers=UA, allow_redirects=True, timeout=30)
        if r.status_code >= 400:
            return None
        return int(r.headers.get("content-length", 0)) or None
    except Exception:
        return None


def dem_tiles(bbox: list[float]):
    xmin, ymin, xmax, ymax = bbox
    for lat in range(math.floor(ymin), math.ceil(ymax)):
        for lon in range(math.floor(xmin), math.ceil(xmax)):
            hemi = "W" if lon < 0 else "E"
            yield f"N{lat:02d}_00_{hemi}{abs(lon):03d}_00"


def expand(source: dict):
    """Yield (key, name, url, path), expanding DEM tiles."""
    if source["kind"] == "dem_tiles":
        for tile in dem_tiles(source["bbox"]):
            yield (
                f"{source['key']}_{tile}",
                f"{source['name']} — {tile}",
                source["url_template"].format(tile=tile),
                source["path_template"].format(tile=tile),
            )
    else:
        yield (source["key"], source["name"], source["url"], source["path"])


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, rel_path: str, key: str, force: bool = False):
    path = ROOT / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0 and not force:
        return "exists", path.stat().st_size, None

    tmp = path.with_suffix(path.suffix + ".part")
    tmp.unlink(missing_ok=True)
    try:
        with requests.get(
            url, headers=UA, stream=True, timeout=(15, 240), allow_redirects=True
        ) as r:
            if r.status_code == 404:
                return "404", 0, None
            r.raise_for_status()
            total = int(r.headers.get("content-length", 0)) or None
            ctype = r.headers.get("content-type", "")
            if "text/html" in ctype and not url.endswith((".html", ".htm")):
                print(f"  warning: server returned {ctype!r}, not a file")
            h = hashlib.sha256()
            n = 0
            last_report = 0
            with tmp.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    h.update(chunk)
                    n += len(chunk)
                    if n - last_report >= 25 * 1024 * 1024 or (total and n >= total):
                        pct = f" ({100 * n / total:5.1f}%)" if total else ""
                        print(f"  ... {human(n)}{pct}", flush=True)
                        last_report = n
        if total and n != total:
            tmp.unlink(missing_ok=True)
            return "partial", n, None
        tmp.replace(path)
        return "downloaded", n, h.hexdigest()
    except Exception as exc:  # noqa: BLE001 - report and continue with the next file
        tmp.unlink(missing_ok=True)
        return f"error: {exc}", 0, None


def read_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    with MANIFEST.open(newline="", encoding="utf-8") as f:
        return {row["key"]: row for row in csv.DictReader(f)}


def write_manifest(rows: dict[str, dict]) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS)
        w.writeheader()
        for key in sorted(rows):
            w.writerow({col: rows[key].get(col, "") for col in MANIFEST_COLS})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tier", default="core", choices=["core", "deferred", "all"])
    ap.add_argument("--only", help="comma-separated keys or prefixes")
    ap.add_argument("--list", action="store_true", help="list all sources and exit")
    ap.add_argument("--dry-run", action="store_true", help="show what would be downloaded")
    ap.add_argument("--force", action="store_true", help="re-download existing files")
    args = ap.parse_args()

    sources = load_sources()

    if args.list:
        print(f"{'key':38s} {'tier':9s} {'dl':3s} {'size':10s} name")
        for s in sources:
            if s["kind"] == "dem_tiles":
                n = len(list(dem_tiles(s["bbox"])))
                size = f"{n} tiles"
            else:
                size = human(head_size(s.get("url", ""))) if s.get("download") else "—"
            print(f"{s['key']:38s} {s['tier']:9s} {str(s.get('download', False)):3s} {size:10s} {s['name']}")
        return

    selected = [
        s for s in sources
        if (args.tier == "all" or s["tier"] == args.tier) and s.get("download", False)
    ]
    if args.only:
        wanted = [x.strip() for x in args.only.split(",") if x.strip()]
        selected = [
            s for s in selected
            if any(s["key"] == w or s["key"].startswith(w) for w in wanted)
        ]
    if not selected:
        print("No sources selected.")
        return

    plan = [(s, *item) for s in selected for item in expand(s)]
    print(f"Selected {len(plan)} files from {len(selected)} source groups.")
    if args.dry_run:
        for _, key, _, url, path in plan:
            print(f"  {key:44s} -> {path}")
        return

    rows = read_manifest()
    for s, key, name, url, path in plan:
        if not url:
            continue
        print(f"\n[{key}] {name}")
        print(f"  {url}")
        status, nbytes, digest = download(url, path, key, force=args.force)
        print(f"  -> {status} ({human(nbytes)})")
        previous = rows.get(key, {})
        if status == "exists" and not digest and not previous.get("sha256"):
            digest = sha256(ROOT / path)
        rows[key] = {
            "key": key,
            "name": name,
            "tier": s["tier"],
            "url": url,
            "path": path,
            "bytes": nbytes,
            "sha256": digest or previous.get("sha256", ""),
            "status": status,
            "license": s.get("license", ""),
            "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "note": s.get("note", ""),
        }
        write_manifest(rows)

    write_manifest(rows)
    print(f"\nManifest: {MANIFEST}")


if __name__ == "__main__":
    main()
