"use client";
// Small vector map shared by the printable brief and the dashboard: commune
// outlines plus one dot per located douar, coloured by EARI.
import { useState } from "react";
import { CONFIG } from "@/lib/config";
import type { DataBundle, Village } from "@/lib/types";

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

/** Same EARI ramp and stops as the main map. */
function eariColor(e: number | null | undefined): string {
  if (e == null) return "#cbd5e1";
  const s = CONFIG.indicators.eari.stops, c = CONFIG.rampColors.map(hex);
  for (let i = 0; i < 3; i++) {
    if (e <= s[i + 1] || i === 2) {
      const t = Math.max(0, Math.min(1, (e - s[i]) / (s[i + 1] - s[i])));
      return `rgb(${c[i].map((x, j) => Math.round(x + (c[i + 1][j] - x) * t)).join(",")})`;
    }
  }
  return CONFIG.rampColors[3];
}

type Props = {
  data: DataBundle;
  province?: string;
  focus: string;
  onPick: (code: string) => void;
  hint?: string;
  ariaLabel?: string;
};

export default function MiniMap({ data, province, focus, onPick, hint, ariaLabel }: Props) {
  const [hover, setHover] = useState<string | null>(null);
  const vs = data.villages.filter((v): v is Village & { lon: number; lat: number } =>
    v.lon != null && v.lat != null && (!province || v.province === province));
  if (!vs.length) return null;

  const W = 380, H = 300, pad = 10;
  const lon0 = Math.min(...vs.map((v) => v.lon)), lon1 = Math.max(...vs.map((v) => v.lon));
  const lat0 = Math.min(...vs.map((v) => v.lat)), lat1 = Math.max(...vs.map((v) => v.lat));
  const kx = Math.cos((((lat0 + lat1) / 2) * Math.PI) / 180);
  const sc = Math.min((W - 2 * pad) / ((lon1 - lon0) * kx), (H - 2 * pad) / (lat1 - lat0));
  const px = (lon: number) => (pad + (lon - lon0) * kx * sc).toFixed(1);
  const py = (lat: number) => (H - pad - (lat - lat0) * sc).toFixed(1);

  const feats = (data.communeGeo?.features ?? []).filter((f) => f.properties.in_pilot && (!province || f.properties.province === province));
  const polys = feats.map((f) => {
    const code = String(f.properties.commune_code);
    const coords: number[][][][] = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    const d = coords.map((poly) => poly.map((ring) => "M" + ring.map(([x, y]) => `${px(x)},${py(y)}`).join("L") + "Z").join("")).join("");
    const on = !!focus && code === focus;
    const hv = hover === code && !on;
    return (
      <path key={code} d={d} className="mm-c"
        fill={on ? "#dbeafe" : hv ? "#eef2ff" : "#f8fafc"} stroke={on ? "#2563eb" : hv ? "#93a4c3" : "#cbd5e1"} strokeWidth={on ? 2 : hv ? 1.4 : 0.8}
        onMouseEnter={() => setHover(code)} onMouseLeave={() => setHover((h) => (h === code ? null : h))}
        onClick={() => onPick(on ? "" : code)}>
        <title>{String(f.properties.commune_name_fr)}{on ? " · cliquer pour revenir à la vue précédente" : ""}</title>
      </path>
    );
  });

  // The selected commune's outline is drawn again on top so its neighbours do not hide it.
  const top = feats.find((f) => focus && String(f.properties.commune_code) === focus);
  const dots = [...vs].sort((a, b) => (a.eari ?? a.isolation_score_winter ?? 0) - (b.eari ?? b.isolation_score_winter ?? 0)).map((v) => {
    const top20 = v.eari_top20 === 1;
    return (
      <circle key={v.douar_code} cx={px(v.lon)} cy={py(v.lat)} r={(1.2 + Math.sqrt(v.population || 0) / 14).toFixed(1)}
        fill={eariColor(v.eari ?? v.isolation_score_winter)} opacity={focus && v.commune_code !== focus ? 0.22 : 0.92}
        stroke={top20 ? "#0f172a" : "none"} strokeWidth={top20 ? 1.1 : 0} strokeOpacity={focus && v.commune_code !== focus ? 0.3 : 1} />
    );
  });

  const hoverName = hover ? data.communeByCode.get(hover)?.commune_name_fr : null;
  const defaultHint = focus
    ? "Cliquez à nouveau sur la commune pour revenir à la vue précédente"
    : "Cliquez sur une commune pour afficher sa fiche";

  return (
    <div className="mm">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={ariaLabel ?? "Carte des douars par indice EARI — cliquer sur une commune pour l'afficher"}>
        {polys}
        {top && <path d={polys.find((p) => p.key === focus)!.props.d} fill="none" stroke="#2563eb" strokeWidth={2} pointerEvents="none" />}
        <g pointerEvents="none">{dots}</g>
      </svg>
      <div className="mm-hint no-print">{hoverName ? <b>{hoverName}</b> : hint ?? defaultHint}</div>
    </div>
  );
}
