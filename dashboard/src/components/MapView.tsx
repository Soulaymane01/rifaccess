"use client";
// MapLibre map: 3D terrain, access raster, communes, facilities, douars, search pin and scenario sites.
// The map is created once; React state is pushed into it by small effects.
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import type { GeoJSONSource, ImageSource, Map as MLMap, Marker } from "maplibre-gl";
import { CONFIG } from "@/lib/config";
import { facilityIcon } from "@/lib/facilityIcon";
import { fmt } from "@/lib/format";
import { SITE_COLORS, siteClass, siteFlags } from "@/lib/sites";
import { buildMeasureEstimate, haversineKm } from "@/lib/measure";
import { getRoute } from "@/lib/routes";
import { vehicleSvg } from "@/lib/vehicleIcon";
import { getState, selectCommune, selectDouar, setState, useUI, type UIState } from "@/lib/store";
import type { DataBundle, RouteKind, Row, Village } from "@/lib/types";

type ML = typeof import("maplibre-gl");
type Expr = any; // eslint-disable-line @typescript-eslint/no-explicit-any -- MapLibre style expressions

const indicatorField = (s: Pick<UIState, "indicator" | "season">): string => {
  const f = CONFIG.indicators[s.indicator].field;
  return typeof f === "string" ? f : f[s.season];
};

function douarsGeoJSON(villages: Village[], field: string) {
  return {
    type: "FeatureCollection" as const,
    features: villages.filter((v) => v.lon != null && v.lat != null && Number.isFinite(v.lon) && Number.isFinite(v.lat)).map((v) => ({
      type: "Feature" as const,
      geometry: { type: "Point" as const, coordinates: [v.lon, v.lat] },
      properties: { code: v.douar_code, commune: v.commune_code, conf: v.geolocation_confidence, pop: v.population || 0, val: (v[field] as number | null) ?? -1 },
    })),
  };
}

const colorExpr = (key: UIState["indicator"]): Expr => {
  const s = CONFIG.indicators[key].stops, c = CONFIG.rampColors;
  return ["case", ["<", ["get", "val"], 0], "#94a3b8", ["interpolate", ["linear"], ["get", "val"], s[0], c[0], s[1], c[1], s[2], c[2], s[3], c[3]]];
};

// Zoom must be the top-level input; "add" enlarges the ring around the selected douar.
const radiusExpr = (add = 0): Expr => ["interpolate", ["linear"], ["zoom"],
  8, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 2.5 + add, 60, 9 + add],
  12, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 5 + add, 60, 18 + add]];

const facilityFilter = (s: Pick<UIState, "view" | "scen" | "layers">): Expr => {
  // Scenarios view: the equipment being planned (and hospitals for health); map view: the layers switched on.
  const types = s.view === "scen"
    ? (s.scen.type === "health" ? ["health_centre", "hospital"] : ["primary_school"])
    : Object.entries(CONFIG.facilityTypes).filter(([, t]) => s.layers[t.group]).map(([k]) => k);
  return ["in", ["get", "type"], ["literal", types]];
};

const accessUrl = (season: UIState["season"]) => `${CONFIG.layersBase}access_health_${season === "summer" ? "summer" : "winter"}.png`;

function Tooltip({ f, data, s }: { f: { layer: string; props: Row }; data: DataBundle; s: UIState }): ReactNode {
  if (f.layer === "region-douars" || f.layer === "douars") {
    const v = data.byCode.get(String(f.props.code));
    if (!v) return null;
    if (v.regional) return (
      <>
        <div className="tt-k">Douar · {v.province}</div><b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
        <div>{v.commune_name_fr} · {fmt(v.population)} hab.</div>
        <div className="s" style={{ color: "#cbd5e1" }}>Hors analyse R1 · estimation M1 : {fmt(v.m1_pred_winter_min)} min (santé, hiver)</div>
      </>
    );
    const ind = CONFIG.indicators[s.indicator];
    return (
      <>
        <div className="tt-k">Douar</div><b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
        <div>{v.commune_name_fr} · {fmt(v.population)} hab.</div>
        <div className="s">{v.level.label} · {ind.label.toLowerCase()} : {fmt(v[indicatorField(s)])}{ind.unit === "min" ? " min" : "/100"}</div>
      </>
    );
  }
  if (f.layer === "candidates") {
    const k = data.siteConstraints.get(String(f.props.site_id));
    const flags = siteFlags(k);
    const commune = k ? data.communeByCode.get(String(k.commune_code))?.commune_name_fr : undefined;
    return (
      <>
        <div className="tt-k">Site candidat</div><b>{String(f.props.site_id)}</b>{commune && <div>{commune}</div>}
        <div className="s">{flags.length ? flags.map((x) => x.text).join(" · ") : "✓ aucune contrainte repérée"}</div>
      </>
    );
  }
  if (f.layer === "facilities") {
    const p = f.props, t = CONFIG.facilityTypes[p.type];
    return (
      <>
        <div style={{ fontWeight: 700 }}>{p.name || t?.label || p.type}</div><div>{p.category_label || t?.label || p.type}{p.category && !String(p.category).includes("_") ? ` (${p.category})` : ""}</div>
        <div style={{ color: "#94a3b8", fontSize: 11 }}>Source : {p.source || "–"}{p.confidence != null ? ` · confiance ${fmt(100 * p.confidence)} %` : ""}</div>
      </>
    );
  }
  const c = data.communeByCode.get(String(f.props.commune_code));
  if (!c) return <><div style={{ fontWeight: 700 }}>{f.props.commune_name_fr}</div><div style={{ color: "#94a3b8" }}>Commune hors analyse R1</div></>;
  return (
    <>
      <div style={{ fontWeight: 700 }}>{c.commune_name_fr}</div><div>{fmt(c.douars)} douars · {fmt(c.population)} hab.</div>
      <div className="s">{fmt(c.population_beyond_60_winter)} hab. au-delà de {CONFIG.thresholdMin} min · priorité {c.r1_priority_rank}/{data.communes.length}</div>
    </>
  );
}

export default function MapView() {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const mlRef = useRef<ML | null>(null);
  const pinRef = useRef<Marker | null>(null);
  const siteRefs = useRef<Marker[]>([]);
  const routeRefs = useRef<Marker[]>([]);
  const routeKeyRef = useRef<string | null>(null);
  const vehicleRef = useRef<{ marker: Marker; raf: number | null } | null>(null);
  const accessUrlRef = useRef<string | null>(null);
  const lastCursor = useRef(0);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [tip, setTip] = useState<{ x: number; y: number; f: { layer: string; props: Row } } | null>(null);

  const data = useUI((s) => s.data)!;
  const view = useUI((s) => s.view);
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const layers = useUI((s) => s.layers);
  const basemap = useUI((s) => s.basemap);
  const measure = useUI((s) => s.measure);
  const scope = useUI((s) => s.scope);
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const listCommune = useUI((s) => s.list.commune);
  const scenType = useUI((s) => s.scen.type);
  const scenProvince = useUI((s) => s.scen.province);
  const showCandidates = useUI((s) => s.scen.showCandidates);
  const selectedSite = useUI((s) => s.scen.selectedSite);
  const pin = useUI((s) => s.pin);
  const sites = useUI((s) => s.sites);
  const route = useUI((s) => s.route);
  const fly = useUI((s) => s.fly);

  // ---- Create the map once ----
  useEffect(() => {
    let cancelled = false;
    let map: MLMap | null = null;
    (async () => {
      let ml: ML;
      try { const mod = (await import("maplibre-gl")) as unknown as ML & { default?: ML }; ml = mod.default ?? mod; } catch { setFailed(true); return; }
      if (cancelled || !container.current) return;
      mlRef.current = ml;
      ml.setWorkerUrl("/maplibre-gl-worker.mjs");
      const b = CONFIG.basemap, V = CONFIG.view;
      map = new ml.Map({
        container: container.current, center: V.center, zoom: V.zoom, pitch: V.pitch, bearing: V.bearing,
        maxPitch: 75, attributionControl: { compact: true },
        style: {
          version: 8,
          glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
          sources: {
            sat: { type: "raster", tiles: [b.satellite], tileSize: 256, maxzoom: 18, attribution: b.satelliteAttribution },
            dem: { type: "raster-dem", tiles: [b.terrain], tileSize: 256, maxzoom: 14, encoding: "terrarium", attribution: b.terrainAttribution },
            hs: { type: "raster-dem", tiles: [b.terrain], tileSize: 256, maxzoom: 14, encoding: "terrarium" },
          },
          layers: [
            { id: "bg", type: "background", paint: { "background-color": "#e7eef5" } },
            { id: "sat", type: "raster", source: "sat", paint: { "raster-saturation": 0.15, "raster-contrast": 0.08 } },
            { id: "hillshade", type: "hillshade", source: "hs", paint: { "hillshade-exaggeration": 0.35, "hillshade-shadow-color": "#1e293b" } },
          ],
          terrain: { source: "dem", exaggeration: b.exaggeration },
        },
      });
      mapRef.current = map;
      (window as unknown as { __rifMap?: MLMap }).__rifMap = map; // handy for debugging in the browser console
      map.addControl(new ml.NavigationControl({ visualizePitch: true }), "bottom-right");
      map.addControl(resetControl(), "bottom-right");
      map.addControl(new ml.ScaleControl({ unit: "metric" }), "bottom-right");
      map.on("load", () => { if (!cancelled && map) { addLayers(map); setReady(true); } });
    })();
    return () => { cancelled = true; map?.remove(); mapRef.current = null; setReady(false); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function resetControl() {
    let el: HTMLDivElement;
    return {
      onAdd(map: MLMap) {
        el = document.createElement("div");
        el.className = "maplibregl-ctrl maplibregl-ctrl-group rif-reset-ctrl";
        el.innerHTML = `<button title="Recentrer sur la région TTH" aria-label="Recentrer">⌖</button><button title="Vue 2D / 3D" aria-label="Basculer 2D/3D" style="font-weight:700;font-size:12px">3D</button>`;
        const [reset, dim] = Array.from(el.querySelectorAll("button"));
        reset.onclick = () => map.flyTo({ ...CONFIG.view, duration: 1200 });
        dim.onclick = () => {
          const flat = map.getPitch() > 5;
          map.setTerrain(flat ? null : { source: "dem", exaggeration: CONFIG.basemap.exaggeration });
          map.easeTo({ pitch: flat ? 0 : CONFIG.view.pitch, bearing: flat ? 0 : CONFIG.view.bearing });
          dim.textContent = flat ? "2D" : "3D";
        };
        return el;
      },
      onRemove() { el?.remove(); },
    };
  }

  function addLayers(map: MLMap) {
    const s = getState();
    if (data.access) {
      accessUrlRef.current = accessUrl(s.season);
      map.addSource("access", { type: "image", url: accessUrlRef.current, coordinates: data.access.coordinates });
      map.addLayer({ id: "access", type: "raster", source: "access", paint: { "raster-opacity": 0.42, "raster-fade-duration": 0 } });
    }
    if (data.communeGeo) {
      map.addSource("communes", { type: "geojson", data: data.communeGeo as Expr });
      map.addLayer({
        id: "communes-fill", type: "fill", source: "communes", filter: ["==", ["get", "in_pilot"], true],
        paint: { "fill-color": ["interpolate", ["linear"], ["get", "beyond"], 0, "#2ea078", 15, "#f0b429", 30, "#e8692e", 50, "#c81e32"], "fill-opacity": 0.22 },
      });
      map.addLayer({ id: "communes-line", type: "line", source: "communes", paint: { "line-color": "#ffffff", "line-width": 1.3, "line-opacity": 0.85 } });
      map.addLayer({ id: "communes-selected", type: "line", source: "communes", filter: ["==", ["get", "commune_code"], ""], paint: { "line-color": "#22d3ee", "line-width": 3.5 } });
    }
    if (data.facilities) {
      map.addSource("facilities", { type: "geojson", data: data.facilities as Expr });
      for (const type of Object.keys(CONFIG.facilityTypes)) {
        const img = facilityIcon(type);
        if (img && !map.hasImage(`fac-${type}`)) map.addImage(`fac-${type}`, img.data, { pixelRatio: 2 });
      }
      map.addLayer({
        id: "facilities", type: "symbol", source: "facilities", filter: facilityFilter(s),
        layout: {
          "icon-image": ["concat", "fac-", ["get", "type"]],
          "icon-size": ["interpolate", ["linear"], ["zoom"], 8, 0.6, 11, 0.85, 14, 1.1],
          "icon-allow-overlap": true, "icon-ignore-placement": true,
        },
      });
    }
    if (data.region.length) {
      map.addSource("region", {
        type: "geojson",
        data: { type: "FeatureCollection", features: data.region.filter((v) => v.lon != null && v.lat != null).map((v) => ({ type: "Feature", geometry: { type: "Point", coordinates: [v.lon, v.lat] }, properties: { code: v.douar_code, conf: v.geolocation_confidence, pop: v.population || 0 } })) } as Expr,
      });
      map.addLayer({
        id: "region-douars", type: "circle", source: "region", layout: { visibility: "none" },
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 1.5, 60, 6], 12, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 4, 60, 14]],
          "circle-color": "#e2e8f0", "circle-opacity": ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.7],
          "circle-stroke-color": "#475569", "circle-stroke-width": 1,
        },
      });
    }
    map.addSource("douars", { type: "geojson", data: douarsGeoJSON(data.villages, indicatorField(s)) as Expr });
    map.addLayer({
      id: "douars", type: "circle", source: "douars", filter: ["in", ["get", "conf"], ["literal", s.conf]],
      paint: {
        "circle-radius": radiusExpr(), "circle-color": colorExpr(s.indicator),
        "circle-opacity": ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.95],
        "circle-stroke-color": ["case", ["==", ["get", "conf"], "unlocated"], "#64748b", "#ffffff"],
        "circle-stroke-width": ["case", ["==", ["get", "conf"], "unlocated"], 1.5, 1.6],
      },
    });
    map.addLayer({ id: "douars-commune", type: "circle", source: "douars", filter: ["==", ["get", "commune"], ""], paint: { "circle-radius": radiusExpr(), "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#2563eb", "circle-stroke-width": 2.5 } });
    map.addLayer({ id: "douars-selected", type: "circle", source: "douars", filter: ["==", ["get", "code"], ""], paint: { "circle-radius": radiusExpr(6), "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#0f172a", "circle-stroke-width": 3 } });

    // Candidate sites (Stage 05c screening colours) — scenarios view only, behind the ★ markers.
    if (data.siteConstraints.size) {
      const seenSites = new Set<string>();
      const candidateRows: Row[] = [];
      for (const k of data.siteConstraints.values()) {
        const key = `${k.province ?? ""}:${k.site_id}`;
        if (seenSites.has(key)) continue;
        seenSites.add(key);
        candidateRows.push(k);
      }
      map.addSource("candidates", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: candidateRows.filter((k) => k.lon != null && k.lat != null).map((k) => ({
            type: "Feature", geometry: { type: "Point", coordinates: [k.lon, k.lat] },
            properties: { site_id: String(k.site_id), cls: siteClass(k), province: String(k.province ?? "") },
          })),
        } as Expr,
      });
      map.addLayer({
        id: "candidates", type: "circle", source: "candidates", layout: { visibility: "none" },
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 3, 12, 6],
          "circle-color": ["match", ["get", "cls"], "r", SITE_COLORS.r, "o", SITE_COLORS.o, SITE_COLORS.g] as Expr,
          "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.2, "circle-opacity": 0.95,
        },
      });
    }

    // Straight-line measure overlay (two points, one line).
    map.addSource("measure", { type: "geojson", data: { type: "FeatureCollection", features: [] } as Expr });
    map.addLayer({
      id: "measure-line-casing", type: "line", source: "measure", layout: { visibility: "none" },
      paint: { "line-color": "#ffffff", "line-width": 5, "line-opacity": 0.9 },
    });
    map.addLayer({
      id: "measure-line", type: "line", source: "measure", layout: { visibility: "none" },
      paint: { "line-color": "#f59e0b", "line-width": 2.6, "line-dasharray": [2, 2] },
    });
    map.addLayer({
      id: "measure-points", type: "circle", source: "measure", layout: { visibility: "none" },
      paint: { "circle-radius": 5, "circle-color": "#f59e0b", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 },
    });

    // « Trajet » (douar card): walk legs dashed, drive leg solid — itinerary from the team's two-leg access engine.
    const emptyRoutes = { type: "FeatureCollection", features: [] } as Expr;
    map.addSource("route-walk", { type: "geojson", data: emptyRoutes });
    map.addSource("route-drive", { type: "geojson", data: emptyRoutes });
    map.addLayer({
      id: "route-drive-case", type: "line", source: "route-drive",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 5, 13, 9] as Expr, "line-opacity": 0.9 },
    });
    map.addLayer({
      id: "route-drive", type: "line", source: "route-drive",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#1d4ed8", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 2.6, 13, 5] as Expr },
    });
    map.addLayer({
      id: "route-walk-case", type: "line", source: "route-walk",
      layout: { "line-cap": "round" },
      paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 4.5, 13, 7.5] as Expr, "line-opacity": 0.8 },
    });
    map.addLayer({
      id: "route-walk", type: "line", source: "route-walk",
      layout: { "line-cap": "butt" },
      paint: { "line-color": "#ea580c", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 2.4, 13, 4] as Expr, "line-dasharray": [1.4, 1.2] },
    });

    // Nearest visible douar within 12 px: fallback when the 3D terrain makes queryRenderedFeatures miss the circles.
    const nearest = (pt: { x: number; y: number }) => {
      const st = getState();
      let best: Village | null = null, bestD = 144;
      for (const v of data.villages) {
        if (v.lon == null || v.lat == null) continue;
        if (!st.conf.includes(v.geolocation_confidence)) continue;
        const p = map.project([v.lon, v.lat]);
        const d = (p.x - pt.x) ** 2 + (p.y - pt.y) ** 2;
        if (d < bestD) { bestD = d; best = v; }
      }
      return best ? { layer: "douars", props: { code: best.douar_code } as Row } : null;
    };
    const pick = (pt: { x: number; y: number }) => {
      const st = getState();
      if (st.view === "scen") {
        // Scenarios: only the candidate sites are interactive.
        if (!(st.scen.showCandidates && map.getLayer("candidates"))) return null;
        const c = map.queryRenderedFeatures([pt.x, pt.y], { layers: ["candidates"] })[0];
        return c ? { layer: "candidates", props: c.properties as Row } : null;
      }
      const ids = ["douars", "region-douars", "facilities", "communes-fill"].filter((l) => map.getLayer(l) && !(l === "region-douars" && st.scope !== "region"));
      const hits = map.queryRenderedFeatures([pt.x, pt.y], { layers: ids }).map((f) => ({ layer: f.layer.id, props: f.properties as Row }));
      const d = hits.find((f) => f.layer === "douars") || nearest(pt) || hits.find((f) => f.layer === "region-douars");
      if (d) return d;
      for (const l of ids.slice(1)) { const h = hits.find((f) => f.layer === l); if (h) return h; }
      return null;
    };
    map.on("mousemove", (e) => {
      if (getState().view === "brief" || getState().view === "method") return;
      const f = pick(e.point);
      map.getCanvas().style.cursor = getState().measure.active ? "crosshair" : f ? (f.layer === "facilities" || f.layer === "candidates" ? "default" : "pointer") : "";
      setTip(f ? { x: e.originalEvent.clientX, y: e.originalEvent.clientY, f } : null);
      const now = performance.now();
      if (now - lastCursor.current > 120) {
        lastCursor.current = now;
        setState({ cursor: { lng: e.lngLat.lng, lat: e.lngLat.lat } });
      }
    });
    map.on("mouseout", () => { setTip(null); setState({ cursor: null }); });
    map.on("click", (e) => {
      const st = getState();
      if (st.measure.active) {
        const p: [number, number] = [e.lngLat.lng, e.lngLat.lat];
        const points = st.measure.points.length >= 2 ? [p] : [...st.measure.points, p];
        setState({ measure: { ...st.measure, points } });
        return;
      }
      if (st.view === "scen") return;
      const f = pick(e.point);
      if (!f) return;
      if (f.layer === "douars" || f.layer === "region-douars") selectDouar(String(f.props.code));
      else if (f.layer === "communes-fill") selectCommune(String(f.props.commune_code), true);
    });
  }

  // ---- Push state into the map ----
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    (m.getSource("douars") as GeoJSONSource).setData(douarsGeoJSON(data.villages, indicatorField({ indicator, season })) as Expr);
    m.setPaintProperty("douars", "circle-color", colorExpr(indicator));
  }, [ready, data, indicator, season]);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    m.setFilter("douars", ["in", ["get", "conf"], ["literal", conf]] as Expr);
  }, [ready, conf]);

  // Straight-line measure overlay.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const src = m.getSource("measure") as GeoJSONSource | undefined;
    if (!src) return;
    const features: Array<Record<string, unknown>> = [];
    if (measure.points.length === 2) {
      features.push({ type: "Feature", geometry: { type: "LineString", coordinates: measure.points }, properties: {} });
    }
    for (const p of measure.points) {
      features.push({ type: "Feature", geometry: { type: "Point", coordinates: p }, properties: {} });
    }
    src.setData({ type: "FeatureCollection", features } as Expr);
    const hasLine = measure.points.length === 2;
    const hasPoints = measure.points.length > 0;
    for (const id of ["measure-line-casing", "measure-line"]) {
      if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", hasLine ? "visible" : "none");
    }
    if (m.getLayer("measure-points")) m.setLayoutProperty("measure-points", "visibility", hasPoints ? "visible" : "none");
    m.triggerRepaint();
  }, [ready, measure.points]);

  // Terrain-aware travel estimate for the direct measure line.
  useEffect(() => {
    const m = mapRef.current;
    if (!ready || !m) return;
    if (measure.points.length !== 2) {
      if (measure.estimate) setState((s) => ({ measure: { ...s.measure, estimate: null } }));
      return;
    }
    const estimate = buildMeasureEstimate(
      measure.points,
      (point) => {
        try {
          const elevation = m.queryTerrainElevation(point);
          return typeof elevation === "number" && Number.isFinite(elevation) ? elevation : null;
        } catch {
          return null;
        }
      },
      season,
      data,
    );
    setState((s) => ({ measure: { ...s.measure, estimate } }));
  }, [ready, measure.points, season, data]);

  // « Trajet » of the douar card: draw the two-leg itinerary (walk dashed with 🚶,
  // drive solid with 🚗), label each leg, and frame the route.
  useEffect(() => {
    const m = mapRef.current, ml = mlRef.current;
    if (!ready || !m || !ml || !m.getSource("route-walk")) return;
    let stale = false;
    const stopVehicle = () => {
      const vehicle = vehicleRef.current;
      if (!vehicle) return;
      if (vehicle.raf != null) cancelAnimationFrame(vehicle.raf);
      vehicle.marker.remove();
      vehicleRef.current = null;
    };
    const startVehicle = (path: [number, number][], kind: RouteKind) => {
      if (path.length < 2) return;
      const cumulative = [0];
      for (let i = 1; i < path.length; i++) cumulative.push(cumulative[i - 1] + haversineKm(path[i - 1], path[i]));
      const total = cumulative[cumulative.length - 1];
      if (!(total > 0)) return;

      const el = document.createElement("div");
      el.className = "route-vehicle-anchor";
      el.setAttribute("aria-hidden", "true");
      const inner = document.createElement("div");
      inner.className = `route-vehicle${kind === "school" ? " school" : ""}`;
      inner.innerHTML = `<span class="route-vehicle-icon">${vehicleSvg(kind)}</span>`;
      el.appendChild(inner);
      const icon = inner.querySelector<HTMLElement>(".route-vehicle-icon");
      const marker = new ml.Marker({ element: el, anchor: "center", opacityWhenCovered: "1" }).setLngLat(path[0]).addTo(m);
      vehicleRef.current = { marker, raf: null };

      // Top-down icons point north by default; rotate them smoothly toward the
      // current segment so the vehicle really looks like it is driving the road.
      let heading = 0;
      const setHeading = (a: [number, number], b: [number, number], immediate = false) => {
        const target = Math.atan2(b[0] - a[0], b[1] - a[1]) * 180 / Math.PI;
        if (immediate) heading = target;
        else {
          const delta = ((target - heading + 540) % 360) - 180;
          heading += delta * 0.22;
        }
        if (icon) icon.style.transform = `rotate(${heading}deg)`;
      };
      setHeading(path[0], path[1], true);

      const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      if (reduced) {
        setHeading(path[path.length - 2], path[path.length - 1], true);
        marker.setLngLat(path[path.length - 1]);
        return;
      }

      const duration = Math.min(14000, Math.max(7000, 5500 + total * 180));
      const started = performance.now();
      const tick = (now: number) => {
        const progress = Math.min(1, (now - started) / duration);
        const eased = progress * progress * (3 - 2 * progress);
        const target = total * eased;
        let i = 1;
        while (i < cumulative.length && cumulative[i] < target) i++;
        if (i >= cumulative.length) i = cumulative.length - 1;
        const a = path[i - 1], b = path[i];
        const span = cumulative[i] - cumulative[i - 1];
        const f = span > 0 ? (target - cumulative[i - 1]) / span : 0;
        marker.setLngLat([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]);
        setHeading(a, b, progress >= 1);
        if (progress < 1) {
          vehicleRef.current = { marker, raf: requestAnimationFrame(tick) };
        } else {
          vehicleRef.current = { marker, raf: null };
        }
      };
      vehicleRef.current = { marker, raf: requestAnimationFrame(tick) };
    };
    const clear = () => {
      stopVehicle();
      routeRefs.current.forEach((mk) => mk.remove());
      routeRefs.current = [];
      const empty = { type: "FeatureCollection", features: [] } as Expr;
      (m.getSource("route-walk") as GeoJSONSource).setData(empty);
      (m.getSource("route-drive") as GeoJSONSource).setData(empty);
    };
    if (!route || view !== "map") { routeKeyRef.current = null; clear(); return; }
    const key = `${route.douar}:${route.kind}`;
    if (routeKeyRef.current !== key) { routeKeyRef.current = key; clear(); }
    const province = getState().data?.byCode.get(route.douar)?.province ?? "Chefchaouen";
    getRoute(route.douar, route.kind, season, province).then((r) => {
      if (stale) return;
      clear();
      if (!r) {
        const d = getState().data;
        setState({ route: null, data: d ? { ...d, warning: "Itinéraire non disponible pour ce douar : fichier de trajet absent ou douar non localisé." } : d });
        return;
      }
      const walks = [r.w1, r.w2].filter((line) => line.length >= 2 && (line[0][0] !== line[1][0] || line[0][1] !== line[1][1]));
      (m.getSource("route-walk") as GeoJSONSource).setData({
        type: "FeatureCollection",
        features: walks.map((coordinates) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } })),
      } as Expr);
      (m.getSource("route-drive") as GeoJSONSource).setData({
        type: "FeatureCollection",
        features: r.d.length >= 2 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: r.d } }] : [],
      } as Expr);

      const meta: Record<RouteKind, { icon: string; title: string }> = {
        hospital: { icon: "🏥", title: "Hôpital" },
        health: { icon: "🩺", title: "Centre de santé" },
        school: { icon: "🏫", title: "École primaire" },
      };
      const kind = meta[route.kind];
      const minutes = (x: number) => (x < 60 ? `${fmt(x)} min` : `${Math.floor(Math.round(x) / 60)} h ${String(Math.round(x) % 60).padStart(2, "0")}`);
      const mid = (c: [number, number][]) => c[Math.floor((c.length - 1) / 2)].map((x, k) => (c.length === 2 ? (c[0][k] + c[1][k]) / 2 : x)) as [number, number];
      const tag = (html: string, cls: string, at: [number, number], title = "", anchor: "bottom" | "right" = "bottom", offset: [number, number] = [0, 0]) => {
        const el = document.createElement("div");
        const inner = document.createElement("div");
        inner.className = `route-tag ${cls}`;
        inner.innerHTML = html;
        if (title) inner.title = title;
        el.appendChild(inner);
        routeRefs.current.push(new ml.Marker({ element: el, anchor, offset, opacityWhenCovered: "1" }).setLngLat(at).addTo(m));
      };
      if (r.w1.length >= 2) tag(`🚶 <b>${minutes(r.walk)}</b>`, "walk", mid(r.w1), "Marche selon la pente et la saison, jusqu'à la piste ou la route la plus proche");
      if (r.d.length >= 2) tag(`🚗 <b>${minutes(r.drive)}</b>`, "drive", mid(r.d), "Trajet en véhicule sur le réseau routier OSM (vitesses de l'équipe)");
      const safeName = (r.name || kind.title).replace(/[<>&]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c] as string));
      tag(`${kind.icon} ${safeName}`, "dest", r.dest, `${kind.title} le plus proche · ${minutes(r.t)} au total`, "right", [-10, -2]);

      const vehiclePath = [...r.w1, ...r.d, ...r.w2].filter((p, i, all) => i === 0 || p[0] !== all[i - 1][0] || p[1] !== all[i - 1][1]);
      startVehicle(vehiclePath, route.kind);

      const pts = [...r.w1, ...r.d, ...r.w2, r.dest];
      const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
      m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], {
        padding: { top: 140, bottom: 120, left: 420, right: 440 }, pitch: 45, maxZoom: 14, duration: 1400,
      });
    });
    return () => { stale = true; stopVehicle(); };
  }, [ready, route, season, view]); // eslint-disable-line react-hooks/exhaustive-deps

  // Basemap choice: satellite, shaded relief, or a plain light canvas.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const vis = (on: boolean) => (on ? "visible" : "none");
    if (m.getLayer("sat")) m.setLayoutProperty("sat", "visibility", vis(basemap === "satellite"));
    if (m.getLayer("hillshade")) m.setLayoutProperty("hillshade", "visibility", vis(basemap !== "light"));
    if (m.getLayer("bg")) m.setPaintProperty("bg", "background-color", basemap === "light" ? "#f4f7fa" : "#e7eef5");
  }, [ready, basemap]);

  // Fullscreen changes the viewport; let MapLibre recompute its canvas size.
  useEffect(() => {
    const onFs = () => setTimeout(() => mapRef.current?.resize(), 80);
    document.addEventListener("fullscreenchange", onFs);
    return () => document.removeEventListener("fullscreenchange", onFs);
  }, []);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const vis = (on: boolean) => (on ? "visible" : "none");
    if (m.getLayer("access")) {
      m.setLayoutProperty("access", "visibility", vis(layers.access));
      const url = accessUrl(season);
      if (url !== accessUrlRef.current) { // updating with the same URL would abort the image still loading
        accessUrlRef.current = url;
        (m.getSource("access") as ImageSource).updateImage({ url, coordinates: data.access!.coordinates });
      }
    }
    if (m.getLayer("communes-fill")) {
      // When the access surface is shown, the commune fill would colour the same area twice.
      m.setLayoutProperty("communes-fill", "visibility", vis(layers.communes && !(data.access && layers.access)));
      m.setLayoutProperty("communes-line", "visibility", vis(layers.communes));
    }
  }, [ready, data, layers, season === "summer"]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    if (m.getLayer("facilities")) m.setFilter("facilities", facilityFilter({ view, layers, scen: getState().scen }));
    m.setPaintProperty("douars", "circle-opacity", view === "scen"
      ? ["case", ["==", ["get", "conf"], "unlocated"], 0.12, 0.4] as Expr
      : ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.95] as Expr);
    setTip(null);
  }, [ready, view, layers, scenType]);

  // Stage 05c constraint layers (park, forests, rivers, flood zones): loaded the first time they are switched on.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const C = CONFIG.constraintLayers;
    const before = m.getLayer("facilities") ? "facilities" : "douars";
    const show = (id: string, on: boolean) => { if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
    const ensure = async (key: keyof typeof C) => {
      const id = `c-${key}`;
      if (m.getSource(id)) return;
      if (key === "flood") {
        const meta = await fetch(CONFIG.layersBase + "flood_zones.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
        if (!meta || m.getSource(id)) return;
        m.addSource(id, { type: "image", url: CONFIG.layersBase + C.flood.file, coordinates: meta.coordinates });
        m.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": 0.85, "raster-fade-duration": 0 } }, before);
        return;
      }
      const data = await fetch(CONFIG.layersBase + C[key].file).then((r) => (r.ok ? r.json() : null)).catch(() => null);
      if (!data || m.getSource(id)) return;
      m.addSource(id, { type: "geojson", data });
      if (key === "rivers") {
        m.addLayer({ id, type: "line", source: id, paint: { "line-color": C.rivers.color, "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1, 12, 2.5] as Expr, "line-opacity": 0.9 } }, before);
      } else {
        m.addLayer({ id, type: "fill", source: id, paint: { "fill-color": C[key].color, "fill-opacity": key === "park" ? 0.25 : 0.35 } }, before);
        m.addLayer({ id: `${id}-line`, type: "line", source: id, paint: { "line-color": C[key].color, "line-width": key === "park" ? 2.5 : 0.8, "line-dasharray": key === "park" ? [3, 2] : [1, 0] } }, before);
      }
    };
    (Object.keys(C) as Array<keyof typeof C>).forEach((key) => {
      const on = layers[key];
      if (on) ensure(key).then(() => { show(`c-${key}`, getState().layers[key]); show(`c-${key}-line`, getState().layers[key]); });
      else { show(`c-${key}`, false); show(`c-${key}-line`, false); }
    });
  }, [ready, layers.park, layers.forest, layers.rivers, layers.flood]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    if (m.getLayer("candidates")) {
      m.setLayoutProperty("candidates", "visibility", view === "scen" && showCandidates ? "visible" : "none");
      m.setFilter("candidates", ["==", ["get", "province"], scenProvince] as Expr);
    }
  }, [ready, view, showCandidates, scenProvince]);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    if (m.getLayer("region-douars")) m.setLayoutProperty("region-douars", "visibility", scope === "region" ? "visible" : "none");
  }, [ready, scope]);

  // Selection rings: the douar, its commune (map/list), or the communes of the scenario sites.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const hlCommune = view === "list" ? listCommune : view === "scen" ? "" : commune || "";
    m.setFilter("douars-selected", ["==", ["get", "code"], view === "scen" ? "" : selected || ""] as Expr);
    m.setFilter("douars-commune", ["==", ["get", "commune"], hlCommune || ""] as Expr);
    if (m.getLayer("communes-selected")) {
      m.setFilter("communes-selected", view === "scen"
        ? ["in", ["get", "commune_code"], ["literal", sites.map((s) => s.commune_code)]] as Expr
        : ["==", ["get", "commune_code"], hlCommune || ""] as Expr);
    }
  }, [ready, view, selected, commune, listCommune, sites]);

  // Location pin, shown when a douar is chosen from the search bar or the list.
  useEffect(() => {
    const m = mapRef.current, ml = mlRef.current;
    pinRef.current?.remove(); pinRef.current = null;
    if (!ready || !m || !ml || !pin) return;
    const v = data.byCode.get(pin); if (!v || v.lon == null || v.lat == null) return;
    const el = document.createElement("div");
    el.className = "pin-anchor"; // MapLibre positions this element: no CSS position/transform on it.
    el.innerHTML = `<div class="pin"><svg width="38" height="50" viewBox="0 0 38 50" aria-hidden="true">
      <path d="M19 49C19 49 3 30 3 18.5A16 16 0 0 1 35 18.5C35 30 19 49 19 49Z" fill="#dc2626" stroke="#fff" stroke-width="3"/>
      <circle cx="19" cy="18.5" r="6.5" fill="#fff"/></svg><span class="pin-pulse"></span></div>`;
    el.title = v.douar_name_ar;
    pinRef.current = new ml.Marker({ element: el, anchor: "bottom", opacityWhenCovered: "1" }).setLngLat([v.lon, v.lat]).addTo(m);
  }, [ready, pin, data]);

  // Scenario sites (stars with the commune name).
  useEffect(() => {
    const m = mapRef.current, ml = mlRef.current;
    siteRefs.current.forEach((mk) => mk.remove()); siteRefs.current = [];
    if (!ready || !m || !ml || view !== "scen") return;
    for (const s of sites) {
      const el = document.createElement("div");
      const wrap = document.createElement("div");
      wrap.className = `site-mk${s.site_id === selectedSite ? " on" : ""}`;
      wrap.tabIndex = 0;
      wrap.setAttribute("role", "button");
      wrap.setAttribute("aria-label", `Site ${s.site_id} à ${s.commune_name_fr} — afficher sa fiche`);
      wrap.title = "Cliquez pour afficher la fiche du site";
      wrap.innerHTML = `<svg width="34" height="34" viewBox="-28 -28 56 56"><path d="M0,-26 L7,-8 L26,-8 L11,4 L17,23 L0,12 L-17,23 L-11,4 L-26,-8 L-7,-8Z" fill="#059669" stroke="#fff" stroke-width="4"/></svg>`;
      const label = document.createElement("span");
      label.textContent = s.commune_name_fr;
      wrap.appendChild(label); el.appendChild(wrap);
      const select = (event: Event) => {
        event.stopPropagation();
        setState({ scen: { ...getState().scen, selectedSite: s.site_id } });
      };
      wrap.addEventListener("click", select);
      wrap.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(event); }
      });
      siteRefs.current.push(new ml.Marker({ element: el, anchor: "top", offset: [0, -17], opacityWhenCovered: "1" }).setLngLat([s.lon, s.lat]).addTo(m));
    }
  }, [ready, view, sites, selectedSite]);

  // Camera moves requested by the store.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m || !fly) return;
    if (fly.bounds) m.fitBounds(fly.bounds, { padding: fly.padding ?? 60, pitch: fly.pitch, maxZoom: fly.maxZoom, duration: 1400 });
    else if (fly.center) m.flyTo({ center: fly.center, zoom: fly.zoom, pitch: fly.pitch ?? CONFIG.view.pitch, bearing: fly.center === CONFIG.view.center ? CONFIG.view.bearing : undefined, duration: 1400 });
  }, [ready, fly?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div id="map" ref={container} role="region" aria-label="Carte des douars" />
      {failed && <div className="error glass-strong">MapLibre n&apos;a pas pu être chargé. Les panneaux fonctionnent, mais pas la carte.</div>}
      {tip && (
        <div className="tooltip" style={{ left: tip.x + 14, top: tip.y + 14 }}>
          <Tooltip f={tip.f} data={data} s={getState()} />
        </div>
      )}
    </>
  );
}
