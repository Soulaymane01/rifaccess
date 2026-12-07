"use client";
// How many douars have 0…5 essential services within reach (winter, team's service bundle).
// Shared by the printable brief and the dashboard.
import { fmt } from "@/lib/format";
import type { Village } from "@/lib/types";

export default function Services({ vs }: { vs: Village[] }) {
  const known = vs.filter((v) => v.service_bundle != null);
  if (!known.length) return null;
  const n = (f: (b: number) => boolean) => known.filter((v) => f(v.service_bundle as number)).length;
  const parts = [
    { k: "5/5", c: "#2ea078", tc: "#0f172a", v: n((b) => b >= 5) },
    { k: "4", c: "#7cbf6b", tc: "#0f172a", v: n((b) => b === 4) },
    { k: "3", c: "#f0b429", tc: "#0f172a", v: n((b) => b === 3) },
    { k: "1–2", c: "#e8692e", tc: "#0f172a", v: n((b) => b === 1 || b === 2) },
    { k: "0", c: "#c81e32", tc: "#ffffff", v: n((b) => b <= 0) },
  ].filter((x) => x.v > 0);
  const zero = n((b) => b <= 0);
  return (
    <div className="svc" title="Services essentiels dans leur seuil en hiver : centre de santé, hôpital, école, collège, route (calcul de l'équipe)">
      <div className="svc-t">Services à portée en hiver (sur 5 : santé, hôpital, école, collège, route)</div>
      <div className="svc-bar">
        {parts.map((x) => (
          <div key={x.k} style={{ flexGrow: x.v, background: x.c, color: x.tc }} title={`${x.k} service(s) : ${fmt(x.v)} douars`}>
            {(100 * x.v) / known.length >= 7 ? `${x.k} · ${fmt(x.v)}` : ""}
          </div>
        ))}
      </div>
      <div className="svc-n">{zero ? `${fmt(zero)} douar${zero > 1 ? "s" : ""} n'${zero > 1 ? "ont" : "a"} aucun des 5 services à portée` : "Tous les douars ont au moins un service à portée"}</div>
    </div>
  );
}
