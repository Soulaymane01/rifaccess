"use client";
// Professional map essentials shared by both map sidebars: basemap, fullscreen,
// cursor coordinates and dataset/source metadata.
import Link from "next/link";
import { useEffect, useState } from "react";
import { fmt } from "@/lib/format";
import { setState, useUI, type Basemap } from "@/lib/store";

const distanceKm = (a: [number, number], b: [number, number]): number => {
  const R = 6371, rad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * rad, dLon = (b[0] - a[0]) * rad;
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
};

const BASEMAPS: Array<{ id: Basemap; label: string }> = [
  { id: "satellite", label: "Satellite" },
  { id: "terrain", label: "Relief" },
  { id: "light", label: "Clair" },
];

function dateLabel(iso: string | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" });
}

export default function MapTools() {
  const data = useUI((s) => s.data)!;
  const basemap = useUI((s) => s.basemap);
  const cursor = useUI((s) => s.cursor);
  const measure = useUI((s) => s.measure);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    const onChange = () => setFullscreen(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { /* browser refused fullscreen */ }
  };

  const coordinate = (value: number, positive: string, negative: string) =>
    `${fmt(Math.abs(value), 4)}° ${value >= 0 ? positive : negative}`;
  const distance = measure.points.length === 2 ? distanceKm(measure.points[0], measure.points[1]) : null;
  const toggleMeasure = () => setState({ measure: { active: !measure.active, points: [] } });

  const generated = dateLabel(data.manifest.generated_at);
  const source = data.source === "api" ? "API PostGIS" : "Fichiers handoff";

  return (
    <div className="map-tools">
      <section className="ds-sec">
        <h3>Fond de carte</h3>
        <div className="basemap-grid" role="group" aria-label="Fond de carte">
          {BASEMAPS.map((b) => (
            <button
              key={b.id}
              type="button"
              className={`bm-btn${basemap === b.id ? " on" : ""}`}
              aria-pressed={basemap === b.id}
              onClick={() => setState({ basemap: b.id })}
            >
              <i className={`bm-swatch bm-${b.id}`} aria-hidden="true" />
              {b.label}
            </button>
          ))}
        </div>
        <button type="button" className="map-tool-btn" aria-pressed={fullscreen} onClick={toggleFullscreen}>
          <span aria-hidden="true">{fullscreen ? "⤡" : "⛶"}</span> {fullscreen ? "Quitter le plein écran" : "Plein écran"}
        </button>
      </section>

      <section className="ds-sec">
        <h3>Coordonnées</h3>
        <div className="map-coords">
          <span>Curseur</span>
          <b>{cursor ? `${coordinate(cursor.lat, "N", "S")} · ${coordinate(cursor.lng, "E", "O")}` : "Survolez la carte"}</b>
        </div>
      </section>

      <section className="ds-sec">
        <h3>Mesure</h3>
        <button type="button" className="map-tool-btn" aria-pressed={measure.active} onClick={toggleMeasure}>
          <span aria-hidden="true">↔</span> {measure.active ? "Quitter la mesure" : "Mesurer une distance"}
        </button>
        {measure.active && (
          <div className="measure-box">
            {measure.points.length === 0 && <p>Cliquez un premier point sur la carte.</p>}
            {measure.points.length === 1 && <p>Cliquez un second point.</p>}
            {measure.points.length === 2 && <p><b>{fmt(distance, 2)} km</b> à vol d&apos;oiseau</p>}
            {measure.points.length > 0 && <button type="button" onClick={() => setState({ measure: { active: true, points: [] } })}>Effacer</button>}
          </div>
        )}
      </section>

      <section className="ds-sec">
        <h3>Données &amp; sources</h3>
        <div className="map-src">
          <span><b>Contrat</b> v{data.manifest.schema_version} · {source}</span>
          {generated && <span><b>Mise à jour</b> {generated}</span>}
          <span>HCP RGPH 2024 · MENPS · OpenStreetMap · Copernicus DEM · WorldPop · ERA5</span>
          <span>Fond satellite Esri/Maxar · relief Mapzen/AWS.</span>
          <span>Validé sur données (desk), pas sur le terrain.</span>
        </div>
      </section>

      <section className="ds-sec">
        <h3>Export</h3>
        <Link href="/brief" className="map-tool-btn">Fiche de synthèse imprimable →</Link>
      </section>
    </div>
  );
}
