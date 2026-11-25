"use client";
import { useRef, useState } from "react";
import { fmt, norm } from "@/lib/format";
import { getState, selectCommune, selectDouar } from "@/lib/store";

interface Hit { kind: "douar" | "commune"; code: string; label: string; tag: string }

function search(q: string): Hit[] {
  const n = norm(q);
  const d = getState().data;
  if (n.length < 2 || !d) return [];
  const communes: Hit[] = d.communes.filter((c) => norm(c.commune_name_fr).includes(n)).slice(0, 4)
    .map((c) => ({ kind: "commune", code: c.commune_code, label: c.commune_name_fr, tag: `commune · ${fmt(c.douars)} douars` }));
  const pool = getState().scope === "region" && d.region.length ? [...d.villages, ...d.region] : d.villages;
  const douars: Hit[] = pool.filter((v) => norm(v.douar_name_ar).includes(n) || v.douar_code.includes(n))
    .sort((a, b) => (a.isolation_rank ?? 1e9) - (b.isolation_rank ?? 1e9)).slice(0, 8)
    .map((v) => ({
      kind: "douar", code: v.douar_code, label: v.douar_name_ar || v.douar_code,
      tag: v.regional ? `${v.commune_name_fr} · ${v.province} · hors pilote` : `${v.commune_name_fr} · ${v.level.label.toLowerCase()}`,
    }));
  return [...communes, ...douars];
}

export default function SearchBox() {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<Hit[]>([]);
  const [active, setActive] = useState(-1);
  const blurTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const pick = (it: Hit | undefined) => {
    if (!it) return;
    setItems([]); setQ("");
    if (it.kind === "douar") selectDouar(it.code, { fly: true, pin: true });
    else selectCommune(it.code);
  };

  return (
    <div className="pill search">
      <span>🔍</span>
      <input
        id="search" type="search" placeholder="Rechercher un douar, une commune, un code…" autoComplete="off" value={q}
        onChange={(e) => { setQ(e.target.value); setItems(search(e.target.value)); setActive(-1); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { setActive((a) => Math.min(items.length - 1, a + 1)); e.preventDefault(); }
          else if (e.key === "ArrowUp") { setActive((a) => Math.max(0, a - 1)); e.preventDefault(); }
          else if (e.key === "Enter") pick(items[Math.max(0, active)]);
          else if (e.key === "Escape") setItems([]);
        }}
        onBlur={() => { blurTimer.current = setTimeout(() => setItems([]), 150); }}
      />
      {items.length > 0 && (
        <div id="results" className="results glass-strong">
          {items.map((it, i) => (
            <button key={it.kind + it.code} className={i === active ? "active" : ""} onMouseDown={(e) => { e.preventDefault(); pick(it); }}>
              <span className={it.kind === "douar" ? "ar" : ""} dir={it.kind === "douar" ? "rtl" : undefined}>{it.label}</span>
              <span className="tag">{it.tag}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
