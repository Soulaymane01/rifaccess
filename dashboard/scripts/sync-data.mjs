// Copies the data the dashboard reads into public/data/ (run automatically before dev and build).
//   ../output/handoff/   -> public/data/handoff/   (team contract, schema 1.x)
//   ../output/tables/    -> public/data/tables/    (validation tables for the Method page)
//   ../output/maps/      -> public/data/maps/      (team maps shown on the Method page)
//   ./data/              -> public/data/layers/    (layers derived from data/interim, see README)
import { copyFileSync, cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const out = join(root, "public", "data");
const jobs = [
  [join(root, "..", "output", "handoff"), join(out, "handoff")],
  [join(root, "..", "output", "tables"), join(out, "tables")],
  [join(root, "..", "output", "maps"), join(out, "maps")],
  [join(root, "data"), join(out, "layers")],
];
mkdirSync(out, { recursive: true });
for (const [src, dst] of jobs) {
  if (!existsSync(src)) { console.warn(`[sync-data] missing ${src} (skipped)`); continue; }
  rmSync(dst, { recursive: true, force: true }); // fresh copy (source files can be read-only)
  cpSync(src, dst, { recursive: true });
  console.log(`[sync-data] ${readdirSync(src).length} files: ${src} -> ${dst}`);
}
// MapLibre 6 needs an explicit worker URL under Next/Turbopack.
const worker = join(root, "node_modules", "maplibre-gl", "dist", "maplibre-gl-worker.mjs");
if (existsSync(worker)) {
  copyFileSync(worker, join(root, "public", "maplibre-gl-worker.mjs"));
  console.log("[sync-data] copied MapLibre worker -> public/maplibre-gl-worker.mjs");
}
