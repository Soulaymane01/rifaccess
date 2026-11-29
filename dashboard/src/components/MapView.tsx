"use client";
// MapLibre map: 3D terrain, access raster, communes, facilities, douars, search pin and scenario sites.
// The map is created once; React state is pushed into it by small effects.
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import type { GeoJSONSource, ImageSource, Map as MLMap, Marker } from "maplibre-gl";
import { CONFIG } from "@/lib/config";
import { facilityIcon } from "@/lib/facilityIcon";
import { fmt } from "@/lib/format";
import { getRoute } from "@/lib/routes";
import { siteFlags } from "@/lib/sites";
import { flyHome, focusMode, getState, selectCommune, selectDouar, setState, useUI, type UIState } from "@/lib/store";
import type { DataBundle, Row, Village } from "@/lib/types";

const HILLSHADE = 0.6; // relief shading (stronger than before so the Rif mountains read in 3D)

type ML = typeof import("maplibre-gl");
type Expr = any; // eslint-disable-line @typescript-eslint/no-explicit-any -- MapLibre style expressions

const indicatorField = (s: Pick<UIState, "indicator" | "season">): string => {
  const f = CONFIG.indicators[s.indicator].field;
  return typeof f === "string" ? f : f[s.season];
};

function douarsGeoJSON(villages: Village[], field: string, topField = "eari_top20") {
  return {
    type: "FeatureCollection" as const,
    features: villages.filter((v) => Number.isFinite(v.lon) && Number.isFinite(v.lat)).map((v) => ({
      type: "Feature" as const,
      geometry: { type: "Point" as const, coordinates: [v.lon, v.lat] },
      properties: { code: v.douar_code, commune: v.commune_code, conf: v.geolocation_confidence, pop: v.population || 0, val: (v[field] as number | null) ?? -1, top: v[topField] === 1 ? 1 : 0 },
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

/** Douar circles. « Message d'abord » (focus): top 20 % EARI in red sized by population, the others as small grey dots. */
function douarPaint(view: UIState["view"], indicator: UIState["indicator"], focus: boolean): Record<string, Expr | number | string> {
  const low = ["==", ["get", "conf"], "low"];
  if (focus && view !== "scen") {
    const top = ["==", ["get", "top"], 1];
    return {
      "circle-radius": ["interpolate", ["linear"], ["zoom"],
        8, ["case", top, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 3.5, 60, 10], 1.8],
        12, ["case", top, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 6, 60, 19], 3.6]],
      "circle-color": ["case", top, "#dc2626", "#e5e7eb"],
      "circle-opacity": ["case", top, ["case", low, 0.55, 0.95], ["case", low, 0.45, 0.8]],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": ["case", top, 1.6, 0],
    };
  }
  return {
    "circle-radius": radiusExpr(), "circle-color": colorExpr(indicator),
    "circle-opacity": view === "scen" ? ["case", low, 0.12, 0.4] : ["case", low, 0.35, 0.95],
    "circle-stroke-color": ["case", low, "#64748b", "#ffffff"],
    "circle-stroke-width": ["case", low, 1.5, 1.6],
  };
}

const facilityFilter = (s: Pick<UIState, "view" | "scen" | "layers">): Expr => {
  // Scenarios view: the equipment being planned (and hospitals for health); map view: the layers switched on.
  const types = s.view === "scen"
    ? (!s.scen.showFacilities ? [] : s.scen.type === "health" ? ["health_centre", "hospital"] : ["primary_school"])
    : Object.entries(CONFIG.facilityTypes).filter(([, t]) => s.layers[t.group]).map(([k]) => k);
  // Only the equipment of Chefchaouen province (the pilot territory) is drawn.
  return ["all", ["in", ["get", "type"], ["literal", types]], ["==", ["get", "province"], "Chefchaouen"]];
};

const accessUrl = (season: UIState["season"]) => `${CONFIG.layersBase}access_health_${season === "summer" ? "summer" : "winter"}.png`;

/** Threshold key (CONFIG.method.thresholds) of each travel-time indicator. */
const TIME_THRESHOLD: Partial<Record<UIState["indicator"], string>> = { health: "health_centre", hospital: "hospital", school: "primary_school", road: "road" };

function Tooltip({ f, data, s }: { f: { layer: string; props: Row }; data: DataBundle; s: UIState }): ReactNode {
  if (f.layer === "region-douars" || f.layer === "douars") {
    const v = data.byCode.get(String(f.props.code));
    if (!v) return null;
    if (v.regional) return (
      <>
        <div className="tt-k">Douar · {v.province}</div><b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
        <div>{v.commune_name_fr} · {fmt(v.population)} hab.</div>
        <div className="s" style={{ color: "#cbd5e1" }}>Hors pilote · estimation M1 : {fmt(v.m1_pred_winter_min)} min (santé, hiver)</div>
      </>
    );
    const ind = CONFIG.indicators[s.indicator];
    const val = v[indicatorField(s)] as number | null;
    // Accessible? EARI views: the team's level ("Accessible" = not isolated). Travel-time views: within the method's
    // threshold for the selected season (health centre 60 min, hospital 120 min, school 30 min, road 30 min on foot).
    const thr = ind.unit === "min" ? CONFIG.method.thresholds[TIME_THRESHOLD[s.indicator] ?? ""] : undefined;
    const ok = ind.unit === "min" ? (val != null && thr != null ? val <= thr : null) : v.level.id === "ok";
    const status = ok ? "Accessible" : ind.unit === "min" ? (ok === false ? `Au-delà de ${fmt(thr)} min` : "Non calculé") : v.level.label;
    return (
      <>
        <div className="tt-k">Douar</div><b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
        <div>{v.commune_name_fr} · {fmt(v.population)} hab.</div>
        <div className="s tt-acc" style={{ color: ok == null ? "#cbd5e1" : ok ? "#7cb8f0" : "#f87171" }}>
          <b>{status}</b> · {ind.label.toLowerCase()} : {fmt(val)}{ind.unit === "min" ? " min" : "/100"}
        </div>
      </>
    );
  }
  if (f.layer === "scen-douars") {
    const v = data.byCode.get(String(f.props.code)), g = s.gain?.rows.find((r) => r.code === String(f.props.code));
    if (!v || !g) return null;
    const what = g.st === "gain"
      ? <>Aujourd&apos;hui {fmt(g.before)} min → <b style={{ color: "#4ade80" }}>{fmt(g.after)} min</b> avec le plan</>
      : g.st === "out" ? <>{g.prio ? "Douar prioritaire (20 % les plus mal desservis). " : ""}Reste à {g.before == null ? "plus de " + s.gain!.thr : fmt(g.after)} min : au-delà de {s.gain!.thr} min</>
      : <>Déjà à {fmt(g.before)} min (sous {s.gain!.thr} min)</>;
    return (
      <>
        <div className="tt-k">Douar</div><b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
        <div>{v.commune_name_fr} · {fmt(g.people)} {s.gain!.type === "health" ? "hab." : "enfants (7-12 ans)"}</div>
        <div className="s">{what} (hiver)</div>
      </>
    );
  }
  if (f.layer === "candidates") {
    const c = data.candById.get(String(f.props.site_id)) ?? data.siteConstraints.get(String(f.props.site_id));
    if (!c) return null;
    const cfg = CONFIG.scenarios[s.scen.type];
    const flags = siteFlags(c);
    const st = String(f.props.st);
    const status = st === "ok" ? "Site candidat valide" : st === "near" ? `Écarté : ${cfg.nearText}` : "Exclu : aire protégée ou zone inondable de 100 ans";
    return (
      <>
        <div className="tt-k">{status}</div><b>{String(f.props.site_id)}</b>{c.commune_name_fr && <div>{c.commune_name_fr}</div>}
        {Number(f.props.sel) === 1 && <div className="s" style={{ color: "#93c5fd" }}>Dans la sélection</div>}
        <div className="s">{flags.length ? flags.map((x) => x.text).join(" · ") : "aucun signal de terrain"}</div>
        {s.scen.picker && st === "ok" && <div className="s">Cliquer pour voir le détail dans la liste</div>}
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
  if (!c) return <><div style={{ fontWeight: 700 }}>{f.props.commune_name_fr}</div><div style={{ color: "#94a3b8" }}>Hors pilote rural</div></>;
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
  const labelRefs = useRef<Marker[]>([]);
  const accessUrlRef = useRef<string | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [tip, setTip] = useState<{ x: number; y: number; f: { layer: string; props: Row } } | null>(null);

  const data = useUI((s) => s.data)!;
  const view = useUI((s) => s.view);
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const layers = useUI((s) => s.layers);
  const scope = useUI((s) => s.scope);
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const listCommune = useUI((s) => s.list.commune);
  const scenType = useUI((s) => s.scen.type);
  const showCandidates = useUI((s) => s.scen.showCandidates);
  const showFacilities = useUI((s) => s.scen.showFacilities);
  const gain = useUI((s) => s.gain);
  const compare = useUI((s) => s.scen.compare);
  const showAll = useUI((s) => s.scen.showAll);
  const showPriority = useUI((s) => s.scen.showPriority);
  const showLinks = useUI((s) => s.scen.showLinks);
  const focus = useUI((s) => focusMode(s.indicator, s.mapAll));
  const pin = useUI((s) => s.pin);
  const sites = useUI((s) => s.sites);
  const fly = useUI((s) => s.fly);
  const intro = useUI((s) => s.intro);
  const didFit = useRef(false);

  // ---- Create the map once ----
  useEffect(() => {
    let cancelled = false;
    let map: MLMap | null = null;
    (async () => {
      let ml: ML;
      try { const mod = (await import("maplibre-gl")) as unknown as ML & { default?: ML }; ml = mod.default ?? mod; } catch { setFailed(true); return; }
      if (cancelled || !container.current) return;
      mlRef.current = ml;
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
            // Imagery dimmed and desaturated so the pilot province (tinted green below) stands out; relief from the hillshade.
            { id: "sat", type: "raster", source: "sat", paint: { "raster-saturation": -0.45, "raster-contrast": 0.1, "raster-brightness-max": 0.62 } },
            { id: "hillshade", type: "hillshade", source: "hs", paint: { "hillshade-exaggeration": HILLSHADE, "hillshade-shadow-color": "#0f1f17", "hillshade-highlight-color": "#ecfccb" } },
          ],
          terrain: { source: "dem", exaggeration: b.exaggeration },
        },
      });
      mapRef.current = map;
      (window as unknown as { __rifMap?: MLMap }).__rifMap = map; // handy for debugging in the browser console
      map.addControl(new ml.NavigationControl({ visualizePitch: true }), "top-right");
      map.addControl(resetControl(), "top-right");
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
        el.className = "maplibregl-ctrl maplibregl-ctrl-group rx-view";
        el.innerHTML = `<button type="button" title="Recentrer sur le territoire pilote" aria-label="Recentrer sur le territoire pilote"><svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="5.2" fill="none" stroke="currentColor" stroke-width="1.7"/><circle cx="10" cy="10" r="1.6" fill="currentColor"/><path d="M10 1.8V4.6M10 15.4V18.2M1.8 10H4.6M15.4 10H18.2" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg></button><button type="button" class="rx-dim" title="Relief 3D activé : cliquer pour une vue 2D à plat" aria-label="Basculer entre vue 3D et vue 2D" aria-pressed="true">3D</button>`;
        const [reset, dim] = Array.from(el.querySelectorAll("button"));
        reset.onclick = () => flyHome(); // frame the Chefchaouen pilot territory (data-driven bounds)
        dim.onclick = () => {
          const flat = map.getPitch() > 5;
          map.setTerrain(flat ? null : { source: "dem", exaggeration: CONFIG.basemap.exaggeration });
          map.easeTo({ pitch: flat ? 0 : CONFIG.view.pitch, bearing: flat ? 0 : CONFIG.view.bearing });
          dim.textContent = flat ? "2D" : "3D";
          dim.setAttribute("aria-pressed", String(!flat));
          dim.title = flat ? "Vue 2D à plat : cliquer pour le relief 3D" : "Relief 3D activé : cliquer pour une vue 2D à plat";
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
      map.addLayer({ id: "access", type: "raster", source: "access", paint: { "raster-opacity": 0.55, "raster-fade-duration": 0 } });
    }
    if (data.communeGeo) {
      map.addSource("communes", { type: "geojson", data: data.communeGeo as Expr });
      // The Chefchaouen pilot province in green, under the data layers: the relief stays visible through it.
      map.addLayer({ id: "prov-green", type: "fill", source: "communes", filter: ["==", ["get", "in_pilot"], true],
        paint: { "fill-color": "#2f9e4f", "fill-opacity": 0.42 } }, map.getLayer("access") ? "access" : undefined);
      map.addLayer({
        id: "communes-fill", type: "fill", source: "communes", filter: ["==", ["get", "in_pilot"], true],
        paint: { "fill-color": ["interpolate", ["linear"], ["get", "beyond"], 0, "#3d8bd9", 15, "#f0b429", 30, "#e8692e", 50, "#c81e32"], "fill-opacity": 0.22 },
      });
      map.addLayer({ id: "communes-line", type: "line", source: "communes", paint: { "line-color": "#d9f99d", "line-width": 1.4, "line-opacity": 0.9 } });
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
          "icon-size": ["interpolate", ["linear"], ["zoom"], 8, 0.5, 10, 0.66, 12, 0.92, 14, 1.1],
          "icon-allow-overlap": true, "icon-ignore-placement": true,
        },
      });
    }
    if (data.region.length) {
      map.addSource("region", {
        type: "geojson",
        data: { type: "FeatureCollection", features: data.region.map((v) => ({ type: "Feature", geometry: { type: "Point", coordinates: [v.lon, v.lat] }, properties: { code: v.douar_code, conf: v.geolocation_confidence, pop: v.population || 0 } })) } as Expr,
      });
      map.addLayer({
        id: "region-douars", type: "circle", source: "region", layout: { visibility: "none" },
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 1.5, 60, 6], 12, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 4, 60, 14]],
          "circle-color": "#e2e8f0", "circle-opacity": ["case", ["==", ["get", "conf"], "low"], 0.35, 0.7],
          "circle-stroke-color": "#475569", "circle-stroke-width": 1,
        },
      });
    }
    map.addSource("douars", { type: "geojson", data: douarsGeoJSON(data.villages, indicatorField(s), s.indicator === "school_eari" ? "school_eari_top20" : "eari_top20") as Expr });
    map.addLayer({
      id: "douars", type: "circle", source: "douars", filter: ["in", ["get", "conf"], ["literal", s.conf]],
      paint: douarPaint(s.view, s.indicator, focusMode(s.indicator, s.mapAll)) as Expr,
    });
    map.addLayer({ id: "douars-commune", type: "circle", source: "douars", filter: ["==", ["get", "commune"], ""], paint: { "circle-radius": radiusExpr(), "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#2563eb", "circle-stroke-width": 2.5 } });
    map.addLayer({ id: "douars-selected", type: "circle", source: "douars", filter: ["==", ["get", "code"], ""], paint: { "circle-radius": radiusExpr(6), "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#0f172a", "circle-stroke-width": 3 } });

    // Scenarios « Avant / Après »: the douars the plan brings under the threshold (green, dashed line to their site).
    // The other douars are hidden unless « Afficher tous les douars » is on (small dark / white dots).
    const empty = { type: "FeatureCollection", features: [] } as Expr;
    map.addSource("scen-lines", { type: "geojson", data: empty });
    map.addSource("scen-douars", { type: "geojson", data: empty });
    map.addLayer({ id: "scen-lines-case", type: "line", source: "scen-lines", layout: { visibility: "none", "line-cap": "round" },
      paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 3, 12, 4.5], "line-opacity": ["match", ["get", "foc"], 2, 0.85, 0.3] as Expr } });
    map.addLayer({ id: "scen-lines", type: "line", source: "scen-lines", layout: { visibility: "none", "line-cap": "round" },
      paint: { "line-color": "#16a34a", "line-width": ["interpolate", ["linear"], ["zoom"], 8, ["match", ["get", "foc"], 2, 3, 1.2], 12, ["match", ["get", "foc"], 2, 4.5, 2]] as Expr,
        // Straight links (the time follows the roads): light by default, full only for the site clicked.
        "line-opacity": ["match", ["get", "foc"], 0, 0.12, 2, 1, 0.5] as Expr, "line-dasharray": [2.2, 1.8] } });
    map.addLayer({ id: "scen-halo", type: "circle", source: "scen-douars", filter: ["==", ["get", "vis"], "gain"], layout: { visibility: "none" },
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, ["+", ["get", "r"], 5], 12, ["+", ["*", ["get", "r"], 1.6], 8]], "circle-color": "#22c55e", "circle-opacity": 0.35 } });
    map.addLayer({ id: "scen-douars", type: "circle", source: "scen-douars", layout: { visibility: "none", "circle-sort-key": ["match", ["get", "vis"], "gain", 3, "soon", 3, "out", 2, 1] },
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, ["get", "r"], 12, ["*", ["get", "r"], 1.6]],
        "circle-color": ["case", ["all", ["==", ["get", "vis"], "out"], ["==", ["get", "prio"], 1]], "#ffffff", ["match", ["get", "vis"], "gain", "#16a34a", "soon", "#c0262d", "out", "#1e1b4b", "#ffffff"]] as Expr,
        "circle-opacity": ["match", ["get", "vis"], "gain", 1, "soon", 1, 0.85],
        "circle-stroke-color": ["case", ["all", ["==", ["get", "vis"], "out"], ["==", ["get", "prio"], 1]], "#d22f41", "#ffffff"] as Expr,
        "circle-stroke-width": ["case", ["all", ["==", ["get", "vis"], "out"], ["==", ["get", "prio"], 1]], 2.6, ["match", ["get", "vis"], "gain", 2.4, "soon", 2.4, "out", 0.8, 0]] as Expr,
        "circle-stroke-opacity": ["match", ["get", "vis"], "out", 0.6, 1],
      } });

    // Candidate sites (all 523 feasible sites): valid for the equipment type, near an existing facility, or excluded.
    // Data and styling are pushed by the effect below (type, picker draft, focus). Never the suitability score.
    map.addSource("candidates", { type: "geojson", data: empty });
    map.addLayer({
      id: "candidates", type: "circle", source: "candidates", layout: { visibility: "none", "circle-sort-key": ["+", ["*", ["get", "sel"], 10], ["match", ["get", "st"], "ok", 2, 1]] } as Expr,
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, ["case", ["==", ["get", "sel"], 1], 5.5, ["==", ["get", "st"], "ok"], 3.2, 2.4], 12, ["case", ["==", ["get", "sel"], 1], 9, ["==", ["get", "st"], "ok"], 6, 4.5]] as Expr,
        "circle-color": ["case", ["==", ["get", "sel"], 1], "#1d4ed8", ["match", ["get", "st"], "ok", ["case", ["==", ["get", "flag"], 1], "#d97706", "#2563eb"], "near", "#cbd5e1", "#94a3b8"]] as Expr,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": ["case", ["==", ["get", "sel"], 1], 2.4, 1.2] as Expr,
        "circle-opacity": ["match", ["get", "st"], "ok", 0.95, 0.45] as Expr,
      },
    });
    map.addLayer({
      id: "candidates-focus", type: "circle", source: "candidates", filter: ["==", ["get", "foc"], 1], layout: { visibility: "none" },
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 15, 12, 24] as Expr, "circle-color": "rgba(5,150,105,0.12)", "circle-stroke-color": "#059669", "circle-stroke-width": 3 },
    });

    // « Trajet » (douar card): walk legs dashed, drive leg solid — itinerary from the team's two-leg access engine.
    map.addSource("route-walk", { type: "geojson", data: empty });
    map.addSource("route-drive", { type: "geojson", data: empty });
    map.addLayer({ id: "route-drive-case", type: "line", source: "route-drive", layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 5, 13, 9] as Expr, "line-opacity": 0.9 } });
    map.addLayer({ id: "route-drive", type: "line", source: "route-drive", layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#1d4ed8", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 2.6, 13, 5] as Expr } });
    map.addLayer({ id: "route-walk-case", type: "line", source: "route-walk", layout: { "line-cap": "round" },
      paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 4.5, 13, 7.5] as Expr, "line-opacity": 0.8 } });
    map.addLayer({ id: "route-walk", type: "line", source: "route-walk", layout: { "line-cap": "butt" },
      paint: { "line-color": "#ea580c", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 2.4, 13, 4] as Expr, "line-dasharray": [1.4, 1.2] } });
    // Existing equipment above the douar circles, so health centres inside the pilot stay visible (below the route).
    if (map.getLayer("facilities")) map.moveLayer("facilities", "route-drive-case");

    // Nearest visible douar within 12 px: fallback when the 3D terrain makes queryRenderedFeatures miss the circles.
    const nearest = (pt: { x: number; y: number }) => {
      const st = getState();
      let best: Village | null = null, bestD = 144;
      for (const v of data.villages) {
        if (!st.conf.includes(v.geolocation_confidence) || !Number.isFinite(v.lon)) continue;
        const p = map.project([v.lon, v.lat]);
        const d = (p.x - pt.x) ** 2 + (p.y - pt.y) ** 2;
        if (d < bestD) { bestD = d; best = v; }
      }
      return best ? { layer: "douars", props: { code: best.douar_code } as Row } : null;
    };
    const pick = (pt: { x: number; y: number }) => {
      const st = getState();
      if (st.view === "scen") {
        // Scenarios: candidate sites (when shown), then the douars of the « Avant / Après » map.
        const ids = [(st.scen.showCandidates || st.scen.picker) && "candidates", st.gain?.complete && "scen-douars"].filter((l): l is string => !!l && !!map.getLayer(l));
        if (!ids.length) return null;
        const hits = map.queryRenderedFeatures([pt.x, pt.y], { layers: ids });
        const c = hits.find((f) => f.layer.id === "candidates") || hits.find((f) => f.layer.id === "scen-douars");
        return c ? { layer: c.layer.id, props: c.properties as Row } : null;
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
      map.getCanvas().style.cursor = f ? (["facilities", "scen-douars"].includes(f.layer) ? "default" : "pointer") : "";
      setTip(f ? { x: e.originalEvent.clientX, y: e.originalEvent.clientY, f } : null);
    });
    map.on("mouseout", () => setTip(null));
    map.on("click", (e) => {
      if (getState().view === "scen") {
        // Scenarios: the plan is set in the right panel; a click on a candidate site only shows it (tooltip on hover).
        return;
      }
      const f = pick(e.point);
      if (!f) return;
      if (f.layer === "douars" || f.layer === "region-douars") selectDouar(String(f.props.code));
      else if (f.layer === "communes-fill") selectCommune(String(f.props.commune_code), true);
    });
  }

  // ---- Push state into the map ----
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    (m.getSource("douars") as GeoJSONSource).setData(douarsGeoJSON(data.villages, indicatorField({ indicator, season }), indicator === "school_eari" ? "school_eari_top20" : "eari_top20") as Expr);
  }, [ready, data, indicator, season]);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    for (const [k, v] of Object.entries(douarPaint(view, indicator, focus))) m.setPaintProperty("douars", k, v);
  }, [ready, view, indicator, focus]);

  // Focus mode: name the 3 communes with the most priority douars (HTML labels, clicks pass through to the douars).
  useEffect(() => {
    const m = mapRef.current, ml = mlRef.current;
    labelRefs.current.forEach((mk) => mk.remove()); labelRefs.current = [];
    if (!ready || !m || !ml || view !== "map" || !focus) return;
    const key = indicator === "school_eari" ? "school_eari_top20" : "eari_top20";
    const by = new Map<string, Village[]>();
    for (const v of data.villages) if (v[key] === 1 && conf.includes(v.geolocation_confidence)) by.set(v.commune_name_fr, [...(by.get(v.commune_name_fr) || []), v]);
    labelRefs.current = [...by.entries()].sort((a, b) => b[1].length - a[1].length).slice(0, 3).map(([name, vs]) => {
      const el = document.createElement("div");
      el.className = "clabel";
      el.textContent = `${name} · ${vs.length}`;
      el.title = `${vs.length} douars prioritaires dans la commune de ${name}`;
      const lon = vs.reduce((a, v) => a + v.lon, 0) / vs.length, lat = vs.reduce((a, v) => a + v.lat, 0) / vs.length;
      return new ml.Marker({ element: el, anchor: "bottom", offset: [0, -10] }).setLngLat([lon, lat]).addTo(m);
    });
  }, [ready, data, view, indicator, focus, conf]);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    m.setFilter("douars", ["in", ["get", "conf"], ["literal", conf]] as Expr);
  }, [ready, conf]);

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
    setTip(null);
  }, [ready, view, layers, scenType, showFacilities]);

  // « Avant / Après »: draw the selected plan's effect on the usual map (satellite + access surface).
  const scenFocus = useUI((s) => s.scen.focus);
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m || !m.getLayer("scen-douars")) return;
    const on = view === "scen" && !!gain?.complete;
    const after = compare === "after";
    m.setLayoutProperty("douars", "visibility", on ? "none" : "visible");
    for (const id of ["scen-douars", "scen-halo"]) m.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    for (const id of ["scen-lines-case", "scen-lines"]) m.setLayoutProperty(id, "visibility", on && after && showLinks ? "visible" : "none");
    // Always: the douars the plan changes. Options: priority douars still beyond the threshold, or every douar.
    const changed = ["in", ["get", "vis"], ["literal", ["gain", "soon"]]];
    const prioLeft = ["all", ["==", ["get", "vis"], "out"], ["==", ["get", "prio"], 1]];
    m.setFilter("scen-douars", (showAll ? null : showPriority ? ["any", changed, prioLeft] : changed) as Expr);
    if (!on) return;
    const maxP = Math.max(1, ...gain!.rows.map((r) => r.people));
    const feats = gain!.rows.map((r) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [r.lon, r.lat] },
      // Before: the douars the plan will reach stay big but red, so the switch to green is easy to follow.
      properties: { code: r.code, vis: r.st === "gain" ? (after ? "gain" : "soon") : r.st, prio: r.prio ? 1 : 0,
        r: r.st === "in" ? 2 : r.st === "out" ? (r.prio ? 3.2 : 2.2) + 2.5 * Math.sqrt(r.people / maxP) : 5 + 9 * Math.sqrt(r.people / maxP) },
    }));
    // Links: every selected site → every douar it brings under the threshold (a douar reached by two sites gets two
    // links), so each retained site shows the douars it serves. Focused site (clicked in the list): its links stand out.
    const pos = new Map(sites.map((st) => [String(st.site_id), [st.lon, st.lat]]));
    const gained = new Map(gain!.gainRows.map((r) => [r.code, r]));
    const lines: object[] = [];
    for (const id of gain!.ids) {
      const p = pos.get(id); if (!p) continue;
      for (const [code, t] of data.reach?.get(id) || []) {
        const r = gained.get(code);
        if (!r || t > gain!.thr) continue;
        lines.push({ type: "Feature", geometry: { type: "LineString", coordinates: [p, [r.lon, r.lat]] },
          properties: { site: id, foc: scenFocus ? (id === scenFocus ? 2 : 0) : 1 } });
      }
    }
    (m.getSource("scen-douars") as GeoJSONSource).setData({ type: "FeatureCollection", features: feats } as Expr);
    (m.getSource("scen-lines") as GeoJSONSource).setData({ type: "FeatureCollection", features: lines } as Expr);
  }, [ready, view, gain, compare, showAll, showPriority, showLinks, sites, scenFocus, data]);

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

  // Candidate sites: status for the current equipment type, the picker's draft (blue) and the focused site (ring).
  const picker = useUI((s) => s.scen.picker);
  const draft = useUI((s) => s.scen.draft);
  const focusSite = useUI((s) => s.scen.focus);
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m || !m.getSource("candidates")) return;
    const cfg = CONFIG.scenarios[scenType];
    const chosen = new Set(picker ? draft : []);
    (m.getSource("candidates") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: data.candidates.map((c) => ({
        type: "Feature", geometry: { type: "Point", coordinates: [c.lon, c.lat] },
        properties: { site_id: c.site_id, st: c[cfg.candidateKey] === 1 ? "ok" : c.eligible_for_r2 === 1 ? "near" : "excl",
          flag: siteFlags(c).length ? 1 : 0, sel: chosen.has(c.site_id) ? 1 : 0, foc: c.site_id === focusSite ? 1 : 0 },
      })),
    } as Expr);
  }, [ready, data, scenType, picker, draft, focusSite]);
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    const on = view === "scen" && (showCandidates || picker);
    if (m.getLayer("candidates")) m.setLayoutProperty("candidates", "visibility", on ? "visible" : "none");
    if (m.getLayer("candidates-focus")) m.setLayoutProperty("candidates-focus", "visibility", view === "scen" && (on || !!focusSite) ? "visible" : "none");
  }, [ready, view, showCandidates, picker, focusSite]);

  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    if (m.getLayer("region-douars")) m.setLayoutProperty("region-douars", "visibility", scope === "region" && view !== "scen" ? "visible" : "none");
  }, [ready, scope, view]);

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
    const v = data.byCode.get(pin); if (!v) return;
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
      wrap.className = "site-mk";
      wrap.innerHTML = `<svg width="34" height="34" viewBox="-28 -28 56 56"><path d="M0,-26 L7,-8 L26,-8 L11,4 L17,23 L0,12 L-17,23 L-11,4 L-26,-8 L-7,-8Z" fill="#059669" stroke="#fff" stroke-width="4"/></svg>`;
      const label = document.createElement("span");
      label.textContent = s.commune_name_fr;
      wrap.appendChild(label); el.appendChild(wrap);
      siteRefs.current.push(new ml.Marker({ element: el, anchor: "top", offset: [0, -17], opacityWhenCovered: "1" }).setLngLat([s.lon, s.lat]).addTo(m));
    }
  }, [ready, view, sites]);

  // « Trajet » of the douar card: draw the itinerary (walk dashed with 🚶, drive solid with 🚗) and frame it.
  const route = useUI((s) => s.route);
  useEffect(() => {
    const m = mapRef.current, ml = mlRef.current;
    if (!ready || !m || !ml || !m.getSource("route-walk")) return;
    let stale = false;
    const clear = () => {
      routeRefs.current.forEach((mk) => mk.remove()); routeRefs.current = [];
      const empty = { type: "FeatureCollection", features: [] } as Expr;
      (m.getSource("route-walk") as GeoJSONSource).setData(empty);
      (m.getSource("route-drive") as GeoJSONSource).setData(empty);
    };
    if (!route || view !== "map") { clear(); return; }
    getRoute(route.douar, route.kind, season).then((r) => {
      if (stale) return;
      clear();
      if (!r) {
        const d = getState().data;
        setState({ route: null, data: d ? { ...d, warning: "Itinéraire non disponible pour ce douar : lance dashboard/scripts/make_routes.py (fichier routes.json) ou le douar n'est pas localisé." } : d });
        return;
      }
      const walks = [r.w1, r.w2].filter((l) => l.length >= 2 && (l[0][0] !== l[1][0] || l[0][1] !== l[1][1]));
      (m.getSource("route-walk") as GeoJSONSource).setData({ type: "FeatureCollection", features: walks.map((c) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: c } })) } as Expr);
      (m.getSource("route-drive") as GeoJSONSource).setData({ type: "FeatureCollection", features: r.d.length >= 2 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: r.d } }] : [] } as Expr);
      const tag = (html: string, cls: string, at: [number, number], title = "") => {
        const el = document.createElement("div");
        const inner = document.createElement("div");
        inner.className = `route-tag ${cls}`; inner.innerHTML = html; if (title) inner.title = title;
        el.appendChild(inner);
        routeRefs.current.push(new ml.Marker({ element: el, anchor: "bottom", opacityWhenCovered: "1" } as Expr).setLngLat(at).addTo(m));
      };
      const mid = (c: [number, number][]) => c[Math.floor((c.length - 1) / 2)].map((x, k) => (c.length === 2 ? (c[0][k] + c[1][k]) / 2 : x)) as [number, number];
      const mins = (x: number) => (x < 60 ? `${fmt(x)} min` : `${Math.floor(Math.round(x) / 60)} h ${String(Math.round(x) % 60).padStart(2, "0")}`);
      if (r.w1.length >= 2) tag(`🚶 <b>${mins(r.walk)}</b>`, "walk", mid(r.w1), "Marche (pente, saison) jusqu'à la piste ou la route la plus proche");
      if (r.d.length >= 2) tag(`🚗 <b>${mins(r.drive)}</b>`, "drive", mid(r.d), "Trajet en véhicule sur le réseau routier OSM (vitesses de l'équipe)");
      tag(`${route.kind === "health" ? "🏥" : "🏫"} ${r.name ? r.name.replace(/</g, "&lt;") : route.kind === "health" ? "Centre de santé" : "École"}`, "dest", r.dest,
        `${route.kind === "health" ? "Centre de santé" : "École primaire"} le plus proche · ${mins(r.t)} au total`);
      const pts = [...r.w1, ...r.d, ...r.w2, r.dest];
      const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
      m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
        { padding: { top: 140, bottom: 120, left: 280, right: 440 }, pitch: 45, maxZoom: 14, duration: 1400 });
    });
    return () => { stale = true; };
  }, [ready, route, season, view]); // eslint-disable-line react-hooks/exhaustive-deps

  // Scenarios: flat 2D map (distances and links read true); the 3D relief comes back on leaving if it was on.
  const was3d = useRef<boolean | null>(null);
  useEffect(() => {
    const m = mapRef.current;
    if (!m || !ready) return;
    const dim = document.querySelector<HTMLButtonElement>(".rx-dim");
    if (view === "scen") {
      if (was3d.current === null) was3d.current = !!m.getTerrain();
      m.setTerrain(null);
      m.easeTo({ pitch: 0, bearing: 0, duration: 600 });
      if (dim) { dim.textContent = "2D"; dim.setAttribute("aria-pressed", "false"); }
    } else if (was3d.current !== null) {
      if (was3d.current) {
        m.setTerrain({ source: "dem", exaggeration: CONFIG.basemap.exaggeration });
        if (view === "map") m.easeTo({ pitch: CONFIG.view.pitch, bearing: CONFIG.view.bearing, duration: 800 });
        if (dim) { dim.textContent = "3D"; dim.setAttribute("aria-pressed", "true"); }
      }
      was3d.current = null;
    }
  }, [view, ready]);

  // On first load, frame the Chefchaouen pilot territory so it fills the map (spec: focus on the pilot).
  // Skipped while the introduction is driving the camera; it calls flyHome() itself when the visitor enters.
  useEffect(() => {
    if (!ready || didFit.current || intro) return;
    if (getState().view !== "map") return;
    didFit.current = true;
    flyHome();
  }, [ready, intro]);

  // Camera moves requested by the store.
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m || !fly) return;
    if (fly.bounds) m.fitBounds(fly.bounds, { padding: fly.padding ?? 60, pitch: fly.pitch, maxZoom: fly.maxZoom, duration: 1400 });
    else if (fly.center) m.flyTo({ center: fly.center, zoom: fly.zoom, pitch: fly.pitch ?? CONFIG.view.pitch, bearing: fly.bearing ?? (fly.center === CONFIG.view.center ? CONFIG.view.bearing : undefined), duration: fly.duration ?? 1400 });
  }, [ready, fly?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- Introduction: reveal the real territory layer by layer (satellite → relief → roads → douars → services),
  //      or ("plan") only the relief, the commune limits and the real scenario layers of the solution sequence ----
  // Saves each layer's visibility on entry and restores it when the intro hands the map back ("" stage).
  const cine = useUI((s) => s.cine);
  const savedVis = useRef<Record<string, string> | null>(null);
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return;
    // The scenario layers (sites, served douars, links) keep their own logic: the "plan" stage shows them over the bare relief.
    const ids = (m.getStyle().layers || []).map((l) => l.id).filter((id) => id !== "sat" && id !== "cine-roads" && !id.startsWith("scen-"));
    if (cine && !savedVis.current) {
      savedVis.current = Object.fromEntries(ids.map((id) => [id, String(m.getLayoutProperty(id, "visibility") ?? "visible")]));
      if (!m.getSource("cine-roads")) {
        // Real road network drawn by Esri (same provider as the satellite basemap); used only in the introduction.
        m.addSource("cine-roads", { type: "raster", tiles: [CONFIG.basemap.roads], tileSize: 256, attribution: "Routes © Esri" });
        m.addLayer({ id: "cine-roads", type: "raster", source: "cine-roads", layout: { visibility: "none" }, paint: { "raster-opacity": 0.95, "raster-fade-duration": 600 } }, m.getLayer("communes-fill") ? "communes-fill" : undefined);
      }
    }
    if (!savedVis.current) return;
    const order: Exclude<typeof cine, "">[] = ["raw", "relief", "roads", "douars", "services", "plan"];
    const lvl = cine ? order.indexOf(cine) : -1;
    const show: Record<string, number> = { hillshade: 1, "prov-green": 1, "communes-line": 3, douars: 3, "douars-selected": 3, facilities: 4, access: 4 };
    const plan: Record<string, boolean> = { hillshade: true, "prov-green": true, "communes-line": true };
    for (const id of ids) {
      const want = cine === "" ? savedVis.current[id]
        : cine === "plan" ? (plan[id] ? "visible" : "none")
        : (show[id] !== undefined && lvl >= show[id] ? "visible" : "none");
      if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", want);
    }
    if (m.getLayer("cine-roads")) m.setLayoutProperty("cine-roads", "visibility", cine && lvl >= 2 && cine !== "plan" ? "visible" : "none");
    if (m.getLayer("hillshade")) m.setPaintProperty("hillshade", "hillshade-exaggeration", cine === "relief" || cine === "roads" ? 0.8 : HILLSHADE);
    if (cine === "") savedVis.current = null;
  }, [ready, cine]);

  return (
    <>
      <div id="map" ref={container} aria-label="Carte des douars" />
      {failed && <div className="error glass-strong">MapLibre n&apos;a pas pu être chargé. Les panneaux fonctionnent, mais pas la carte.</div>}
      {tip && (
        <div className="tooltip" style={{ left: tip.x + 14, top: tip.y + 14 }}>
          <Tooltip f={tip.f} data={data} s={getState()} />
        </div>
      )}
    </>
  );
}
