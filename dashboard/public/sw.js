/*
 * RifAccess service worker.
 *
 * Registered only in production by src/components/PwaRegister.tsx, so it never
 * interferes with Next.js dev/HMR. `scripts/build-sw.mjs` injects the build id
 * and the page entries / hashed chunks of the current build after `next build`.
 *
 * Strategy:
 *  - app shell + core TTH data: precached at install, network-first at runtime;
 *  - /_next/static/*: cache-first (content-hashed, immutable);
 *  - other same-origin assets: cache-first with runtime fill;
 *  - API: network-first, cached fallback when offline;
 *  - /data/maps/*: never cached (hundreds of MB);
 *  - external map tiles and fonts: left to the browser.
 */
const BUILD_ID = "__BUILD_ID__"; // replaced by scripts/build-sw.mjs
const VERSION = `rifaccess-${BUILD_ID}`;
const SHELL_CACHE = `${VERSION}-shell`;
const DATA_CACHE = `${VERSION}-data`;
const ASSET_CACHE = `${VERSION}-assets`;
const API_CACHE = `${VERSION}-api`;
const CURRENT_CACHES = new Set([SHELL_CACHE, DATA_CACHE, ASSET_CACHE, API_CACHE]);

const CORE_ASSETS = [
  "/",
  "/offline.html",
  "/manifest.json",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/maskable-192.png",
  "/icons/maskable-512.png",
  "/icons/apple-touch-icon.png",
  "/maplibre-gl-worker.mjs",
  // Core TTH layers loaded by src/lib/data.ts (files fallback when the API is down).
  "/data/layers/access_health.json",
  "/data/layers/severe_summary.json",
  "/data/layers/season_times.csv",
  "/data/layers/health_legs.csv",
  "/data/layers/site_constraints.csv",
  "/data/layers/communes.geojson",
  "/data/layers/facilities.geojson",
  "/data/layers/tth/manifest.json",
  "/data/layers/tth/r1_villages.csv",
  "/data/layers/tth/r1_communes.csv",
  "/data/layers/tth/r2_plans.csv",
  "/data/layers/tth/r2_sites.csv",
  "/data/layers/tth/school_plans.csv",
  "/data/layers/tth/school_sites.csv",
  "/data/layers/access_health_summer.png",
  "/data/layers/access_health_winter.png",
  // Fallback tables for the Method page (small; the large gallery images are
  // deliberately left to the network).
  "/data/tables/desk_m1_by_confidence.csv",
  "/data/tables/desk_rai_by_confidence.csv",
  "/data/tables/desk_threshold_sensitivity.csv",
  "/data/tables/desk_rank_stability.csv",
  "/data/tables/m1_cv_metrics.csv",
  "/data/tables/desk_equity.csv",
  "/data/tables/m1_feature_importance.csv",
  "/data/tables/feature_dictionary.csv",
  "/data/tables/index_equity_groups.csv",
  "/data/tables/index_top20_changes.csv",
  "/data/tables/index_spike_summary.json",
  "/data/tables/r2_sensitivity_summary.csv",
  // Legacy handoff fallback used when the consolidated TTH files are absent.
  "/data/handoff/manifest.json",
  "/data/handoff/r1_villages.csv",
  "/data/handoff/r1_communes.csv",
  "/data/handoff/r2_plans.csv",
  "/data/handoff/r2_sites.csv",
  "/data/handoff/school_plans.csv",
  "/data/handoff/school_sites.csv",
];

// Replaced with a JSON array by scripts/build-sw.mjs.
const BUILD_ASSETS = self.__RIFASSETS__ || [];
const PRECACHE = [...new Set([...CORE_ASSETS, ...BUILD_ASSETS])];

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE);
      await Promise.allSettled(
        PRECACHE.map(async (url) => {
          try {
            await cache.add(new Request(url, { cache: "reload" }));
          } catch (err) {
            // A missing optional file must not block the whole installation.
            console.warn("[RifAccess SW] precache ignoré :", url, err);
          }
        }),
      );
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      const rifKeys = keys.filter((key) => key.startsWith("rifaccess-"));
      // Keep the current build and the previous one: an open tab may still ask
      // for chunks hashed by the previous deployment while it is being updated.
      const versions = [...new Set(rifKeys.map((key) => key.slice("rifaccess-".length).split("-")[0]))];
      const previous = versions.filter((version) => version !== BUILD_ID).sort().pop();
      const keep = new Set(CURRENT_CACHES);
      if (previous) {
        for (const suffix of ["shell", "data", "assets", "api"]) keep.add(`rifaccess-${previous}-${suffix}`);
      }
      await Promise.all(rifKeys.filter((key) => !keep.has(key)).map((key) => caches.delete(key)));
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "SKIP_WAITING" || event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

function isApiRequest(url) {
  return (
    url.pathname.startsWith("/api/") ||
    /\/api\/v\d+\//.test(url.pathname) ||
    url.port === "8000" ||
    url.port === "8001"
  );
}

async function networkFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(request, response.clone());
    return response;
  } catch {
    // Precached entries live in the shell cache, runtime entries in cacheName.
    const cached = await caches.match(request, { ignoreSearch: true });
    if (cached) return cached;
    return Response.error();
  }
}

async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await caches.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) await cache.put(request, response.clone());
  return response;
}

async function cachedPage(request) {
  const cached = await caches.match(request, { ignoreSearch: true });
  if (!cached || !cached.redirected) return cached || null;
  // `serve` redirects /offline.html to /offline; a cached Response with the
  // redirected flag is rejected as a navigation response. Rebuild a clean one.
  const body = await cached.text();
  return new Response(body, { status: cached.status, headers: cached.headers });
}

async function navigation(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(SHELL_CACHE);
      await cache.put(request, response.clone());
    }
    return response;
  } catch {
    const cached = await cachedPage(request);
    if (cached) return cached;
    return (await cachedPage("/offline.html")) || Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // Backend + local RAG: always try the network first, cache for offline reads.
  if (isApiRequest(url)) {
    event.respondWith(networkFirst(request, API_CACHE));
    return;
  }

  // Pages: network-first so a deployed update is picked up, cache as fallback.
  if (request.mode === "navigate") {
    event.respondWith(navigation(request));
    return;
  }

  // External map tiles / terrain / fonts are not guaranteed offline.
  if (url.origin !== self.location.origin) return;

  // 577 MB of GeoTIFF/PNG rasters: too large for a phone's cache storage.
  if (url.pathname.startsWith("/data/maps/")) return;

  if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(request, ASSET_CACHE));
    return;
  }

  if (url.pathname.startsWith("/data/")) {
    event.respondWith(networkFirst(request, DATA_CACHE));
    return;
  }

  event.respondWith(cacheFirst(request, ASSET_CACHE));
});
