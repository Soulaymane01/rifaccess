// Injects the current build's page entries and hashed chunks into out/sw.js.
// Runs automatically after `next build` (npm postbuild) so an installed PWA can
// boot every route offline, even pages the user has not visited yet.
import { existsSync } from "node:fs";
import { readFile, readdir, stat, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const out = join(root, "out");
const swFile = join(out, "sw.js");

if (!existsSync(swFile)) {
  console.warn("[build-sw] out/sw.js introuvable (build ignoré)");
  process.exit(0);
}

const PAGES = ["/", "/assistant/", "/carte/", "/douars/", "/scenarios/", "/brief/", "/method/"];
const assets = new Set(PAGES);

for (const page of PAGES) {
  const htmlFile = join(out, page.slice(1), "index.html");
  if (!existsSync(htmlFile)) {
    console.warn(`[build-sw] page absente : ${page}`);
    continue;
  }
  const html = await readFile(htmlFile, "utf8");
  for (const match of html.matchAll(/(?:src|href)="(\/_next\/static\/[^"]+)"/g)) {
    assets.add(match[1]);
  }
}

// Turbopack loads some chunks and MapLibre assets dynamically, so they are not
// listed in the page HTML. Include every chunk and the production media files
// (dev builds also emit *-dev.* variants, which must not be shipped).
const chunksDir = join(out, "_next", "static", "chunks");
if (existsSync(chunksDir)) {
  for (const file of await readdir(chunksDir)) {
    if (/\.(js|css)$/.test(file)) assets.add(`/_next/static/chunks/${file}`);
  }
}
const mediaDir = join(out, "_next", "static", "media");
if (existsSync(mediaDir)) {
  for (const file of await readdir(mediaDir)) {
    if (/-dev\./.test(file)) continue;
    if (/\.(mjs|js|css|svg|woff2?|png)$/.test(file)) assets.add(`/_next/static/media/${file}`);
  }
}

const buildId = new Date().toISOString().replace(/[-:TZ.]/g, "").slice(0, 14);
const list = [...assets].sort();

let bytes = 0;
for (const url of list) {
  if (!url.startsWith("/_next/")) continue;
  const file = join(out, url.split("?")[0]);
  if (!existsSync(file)) continue;
  try {
    bytes += (await stat(file)).size;
  } catch {
    /* optional asset */
  }
}

let sw = await readFile(swFile, "utf8");
sw = sw.replaceAll("__BUILD_ID__", buildId);
sw = sw.replaceAll("self.__RIFASSETS__", JSON.stringify(list));
await writeFile(swFile, sw);

console.log(
  `[build-sw] ${list.length} entrées précachées (${(bytes / 1024 / 1024).toFixed(1)} Mo), build ${buildId}`,
);
