"use client";
// Interactive cinematic landing shown over the application (first visit of the session, or « Revoir l'introduction »).
//   Accueil      : real photograph of the Rif, the RifAccess promise on the left, three circles on the right.
//   01 Problème  : a real photo of the Rif, then the real satellite image: the camera approaches a real isolated douar.
//                  One sentence, no figures, no interface. Returns to the landing on its own.
//   02 Solution  : real aerial photo, then the real map layers one by one (relief, roads, limits and douars,
//                  access times), then the real « plan équilibré » of the Investment Lab: proposed health centres
//                  and the douars each one brings under the threshold. Returns to the landing on its own.
//   03 Explorer  : enters the platform (Mission Control), no sequence.
// Photos: Wikimedia Commons, CC BY-SA 4.0 (public/intro/CREDITS.md). No video, no invented road or figure.
import { useCallback, useEffect, useRef, useState } from "react";
import { CONFIG } from "@/lib/config";
import { flyCamera, getState, markIntroSeen, setState, setView, useUI, type CineStage, type UIState } from "@/lib/store";

interface Photo { src: string; author: string; page: string; place: string }
const PHOTOS: Photo[] = [
  { src: "intro/rif-talassemtane.jpg", author: "Medxaouen", place: "Talassemtane, province de Chefchaouen",
    page: "https://commons.wikimedia.org/wiki/File:%D8%AC%D8%A8%D8%A7%D9%84_%D8%AA%D9%84%D8%A7%D8%B3%D9%85%D8%B7%D8%A7%D9%86_%D8%B4%D9%81%D8%B4%D8%A7%D9%88%D9%86.jpg" },
  { src: "intro/rif-chrouda.jpg", author: "Othmane.elam", place: "Chrouda, entre Chefchaouen et Oued Laou",
    page: "https://commons.wikimedia.org/wiki/File:Landscape_Chrouda,_between_Chefchaouen_and_Oued_Laou.jpg" },
  { src: "intro/rif-aerien-cote.jpg", author: "Sebaso", place: "Vue aérienne du Rif, d'El Jebha à Tétouan",
    page: "https://commons.wikimedia.org/wiki/File:20141218_-_Marocco_Mediterrane_Coast_(West_Side)_-_Air_Photo_by_sebaso.jpg" },
];
const MAP_IMG = "intro/rif-carte-rifaccess.jpg"; // generated from the real satellite basemap, commune limits and priority douars

// The douar the camera visits: the team's priority n°1 (EARI rank 1) with a high-confidence position,
// so the satellite image really shows its houses. Falls back to the best-ranked high-confidence douar.
const DOUAR = "1510911201009";
const LEN = { problem: 22500, solution: 24500 };
const VEIL_MS = 650;
const EXIT_MS = 900;

type Mode = "hub" | "problem" | "solution";
type Snap = Pick<UIState, "view" | "layers" | "scen" | "brief" | "selected" | "cardOpen" | "commune">;

const Mark = ({ size = 44 }: { size?: number }) => (
  <svg width={size * 1.95} height={size} viewBox="0 0 86 44" aria-hidden="true">
    <path d="M4 40 L28 8 L40 24 L50 12 L82 40" fill="none" stroke="#5ad1ff" strokeWidth="4" strokeLinejoin="round" />
    <path d="M14 40 L28 21 L36 31 L50 20 L70 40" fill="none" stroke="#2f7cf6" strokeWidth="3" strokeLinejoin="round" />
  </svg>
);

// Circle 02: a discreet geospatial reading of the landscape (rings around one site, links to a few points).
const Rings = () => (
  <svg className="hc-rings" viewBox="0 0 100 100" aria-hidden="true">
    <circle cx="52" cy="54" r="15" /><circle cx="52" cy="54" r="27" /><circle cx="52" cy="54" r="39" />
    {[[30, 40], [70, 34], [74, 68], [36, 72]].map(([x, y]) => <g key={x}><line x1="52" y1="54" x2={x} y2={y} /><circle className="d" cx={x} cy={y} r="2.2" /></g>)}
    <circle className="s" cx="52" cy="54" r="3.4" />
  </svg>
);

export default function Intro() {
  const show = useUI((s) => s.intro);
  const data = useUI((s) => s.data);
  const [mode, setMode] = useState<Mode>("hub");
  const [run, setRun] = useState(0);                 // increments at each sequence start (restarts the cues)
  const [veil, setVeil] = useState(false);           // black dissolve between the landing and a sequence
  const [leaving, setLeaving] = useState(false);
  const [photo, setPhoto] = useState(0);             // visible photo, -1 = the live map shows through
  const [cap, setCap] = useState("");                // the one sentence of a sequence
  const [tag, setTag] = useState("");                // small location / source tag
  const [seen, setSeen] = useState<Record<string, boolean>>({});
  const snap = useRef<Snap | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const firstRef = useRef<HTMLButtonElement>(null);
  const busy = useRef(false);

  const douar = data?.villages.find((v) => v.douar_code === DOUAR)
    ?? data?.villages.filter((v) => v.geolocation_confidence === "high").sort((a, b) => (a.eari_rank ?? 1e9) - (b.eari_rank ?? 1e9))[0];

  // Put the platform back exactly as the visitor had it (camera layers, plans, brief, selection).
  const restore = useCallback(() => {
    const s = snap.current;
    setState({ cine: "", ...(s ? { layers: s.layers, scen: { ...s.scen, data: getState().scen.data }, brief: s.brief, selected: s.selected, cardOpen: s.cardOpen, commune: s.commune } : {}) });
    setView(s?.view ?? "map");
  }, []);

  // (Re)open on the landing; remember what the visitor had open.
  useEffect(() => {
    if (!show) return;
    const s = getState();
    snap.current = { view: s.view, layers: s.layers, scen: s.scen, brief: s.brief, selected: s.selected, cardOpen: s.cardOpen, commune: s.commune };
    setMode("hub"); setLeaving(false); setVeil(false); setPhoto(0); setCap(""); setTag(""); setSeen({});
    busy.current = false;
  }, [show]);

  // Dissolve to black, switch, dissolve back.
  const cut = useCallback((f: () => void) => {
    if (busy.current) return;
    busy.current = true;
    setVeil(true);
    window.setTimeout(() => { f(); setVeil(false); busy.current = false; }, VEIL_MS);
  }, []);

  const play = useCallback((m: Exclude<Mode, "hub">) => {
    if (!getState().data) return;
    cut(() => { setCap(""); setTag(""); setPhoto(m === "problem" ? 1 : 2); setMode(m); setRun((r) => r + 1); });
  }, [cut]);

  const home = useCallback(() => {
    cut(() => {
      setSeen((s) => ({ ...s, [mode]: true }));
      setCap(""); setTag(""); setPhoto(0); setMode("hub");
      restore();
    });
  }, [cut, mode, restore]);

  const enter = useCallback(() => {
    if (leaving) return;
    setLeaving(true);
    markIntroSeen();
    restore();
    setView("map");
    window.setTimeout(() => setState({ intro: false }), EXIT_MS);
  }, [leaving, restore]);

  // Sequence cues.
  useEffect(() => {
    if (!show || mode === "hub") return;
    const timers: number[] = [];
    const at = (ms: number, f: () => void) => timers.push(window.setTimeout(f, ms));
    const cine = (c: CineStage) => setState({ cine: c });
    const v = CONFIG.view;
    const d = douar;

    if (mode === "problem" && d) {
      // Wide: a real Rif landscape. Approach: the real satellite image, down to the douar. Then the isolation.
      setPhoto(1); cine("raw");
      flyCamera({ center: v.center, zoom: v.zoom - 0.9, pitch: 30, bearing: 0, duration: 0 });
      at(3200, () => setPhoto(-1));
      at(3300, () => flyCamera({ center: [d.lon, d.lat], zoom: 15.2, pitch: 64, bearing: -38, duration: 9000 }));
      at(10400, () => setTag(`${d.douar_name_ar} · douar de la commune de ${d.commune_name_fr} · image satellite réelle`));
      at(12300, () => { cine("roads"); flyCamera({ center: [d.lon, d.lat], zoom: 13.9, pitch: 66, bearing: 24, duration: 9200 }); });
      at(13400, () => setCap("Pour certains, les services essentiels restent hors de portée."));
      at(LEN.problem, home);
    }

    if (mode === "solution") {
      // Landscape, then the real layers of RifAccess, then the real plan of the Investment Lab.
      setPhoto(2); cine("raw");
      flyCamera({ center: v.center, zoom: v.zoom - 0.6, pitch: 40, bearing: 0, duration: 0 });
      at(2800, () => {
        setPhoto(-1); cine("relief"); setTag("Relief · modèle numérique de terrain");
        flyCamera({ center: v.center, zoom: v.zoom, pitch: v.pitch, bearing: v.bearing, duration: 6000 });
      });
      at(4600, () => { cine("roads"); setTag("Infrastructures · réseau routier (Esri)"); });
      at(6400, () => { cine("douars"); setTag("Limites communales et douars (HCP 2024) · en rouge, les plus isolés"); });
      at(8200, () => { cine("services"); setTag("Accessibilité · temps d'accès calculés, centres de santé"); });
      at(10200, () => {
        const h = CONFIG.scenarios.health.defaults;
        setState((s) => ({ selected: null, cardOpen: false, scen: { ...s.scen, type: "health", budget: h.budget, threshold: h.threshold, objective: "balanced", mode: "pre", compare: "after", planOpen: true, menu: "", gainList: false, showAll: false, showCandidates: false } }));
        setView("scen"); cine("plan");
        setTag("Investment Lab · plan équilibré · centres de santé proposés");
      });
      // Camera on the proposed site that connects the most people (retries while the plan loads).
      const focus = (tries: number) => {
        const { gain, sites } = getState();
        if (!gain?.gainRows.length || !sites.length) { if (tries > 0) at(500, () => focus(tries - 1)); return; }
        const by = new Map<string, number>();
        for (const r of gain.gainRows) if (r.site) by.set(r.site, (by.get(r.site) ?? 0) + r.people);
        const best = sites.slice().sort((a, b) => (by.get(String(b.site_id)) ?? 0) - (by.get(String(a.site_id)) ?? 0))[0];
        const n = gain.gainRows.filter((r) => r.site === String(best.site_id)).length;
        flyCamera({ center: [best.lon, best.lat], zoom: 11.3, pitch: 58, bearing: -20, duration: 5200 });
        setTag(`Centre de santé proposé · ${best.commune_name_fr}${n ? ` · relie ${n} douar${n > 1 ? "s" : ""}` : ""}`);
      };
      at(13000, () => focus(8));
      at(15200, () => setCap("Un investissement stratégique. Plusieurs communautés reliées."));
      at(LEN.solution, home);
    }
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [show, mode, run]); // eslint-disable-line react-hooks/exhaustive-deps

  // The platform stays hidden behind the landing and the sequences; it fades in when the visitor enters.
  useEffect(() => {
    const b = document.body.classList;
    b.toggle("intro-on", show);
    b.toggle("intro-cine", show && !leaving);
    return () => { b.remove("intro-on"); b.remove("intro-cine"); };
  }, [show, leaving]);

  // Keyboard: Escape leaves a sequence for the landing, or the landing for the platform.
  useEffect(() => {
    if (!show) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { if (mode === "hub") enter(); else home(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [show, mode, enter, home]);
  useEffect(() => {
    if (!show) return;
    if (mode === "hub") firstRef.current?.focus({ preventScroll: true }); else rootRef.current?.focus({ preventScroll: true });
  }, [show, mode]);

  if (!show) return null;

  const ready = !!data;
  const credit = photo >= 0 ? PHOTOS[photo] : null;
  const hub = mode === "hub";

  return (
    <div ref={rootRef} tabIndex={-1} className={`intro m-${mode}${photo < 0 ? " live" : ""}${leaving ? " out" : ""}`} role="dialog" aria-modal="true" aria-label="Introduction de RifAccess">
      <div className="in-photos" aria-hidden="true">
        {PHOTOS.map((p, i) => <img key={p.src} src={p.src} alt="" className={i === photo ? "on" : ""} decoding="async" fetchPriority={i === 0 ? "high" : "low"} />)}
      </div>
      <div className="in-shade" aria-hidden="true" />

      {hub ? (
        <main className="hub">
          <section className="hub-txt">
            <div className="hub-brand"><Mark size={26} /><span>RIFACCESS</span></div>
            <h1>La géographie ne devrait pas limiter les opportunités.</h1>
            <p>Comprendre l&apos;isolement. Révéler les inégalités. Mieux décider pour le territoire.</p>
          </section>
          <nav className="hub-circles" aria-label="Découvrir RifAccess">
            <button ref={firstRef} className={`hc hc1${seen.problem ? " seen" : ""}`} onClick={() => play("problem")} aria-disabled={!ready}>
              <span className="hc-img"><img src={PHOTOS[1].src} alt="" /></span>
              <span className="hc-n">01</span>
              <span className="hc-l">Le problème</span>
              <span className="hc-s">{ready ? "Un douar isolé, vu du ciel" : "Chargement de la carte…"}</span>
            </button>
            <button className={`hc hc2${seen.solution ? " seen" : ""}`} onClick={() => play("solution")} aria-disabled={!ready}>
              <span className="hc-img"><img src={PHOTOS[2].src} alt="" /><Rings /></span>
              <span className="hc-n">02</span>
              <span className="hc-l">La solution</span>
              <span className="hc-s">{ready ? "Un site bien choisi, plusieurs douars reliés" : "Chargement de la carte…"}</span>
            </button>
            <button className="hc hc3" onClick={enter}>
              <span className="hc-img"><img src={MAP_IMG} alt="" /></span>
              <span className="hc-n">03</span>
              <span className="hc-l">Explorer</span>
              <span className="hc-s hc-go">Entrer dans la plateforme d&apos;intelligence territoriale <i aria-hidden="true">→</i></span>
            </button>
          </nav>
        </main>
      ) : (
        <>
          <div className="in-top">
            <button className="in-back" onClick={home}><span aria-hidden="true">←</span> Accueil</button>
            {tag && <div className="in-tag-loc" key={tag}>{tag}</div>}
            <button className="in-skip" onClick={enter}>Passer l&apos;introduction</button>
          </div>
          <div className="in-stage" aria-live="polite">
            {cap && <h2 className="in-cap" key={cap}>{cap}</h2>}
          </div>
        </>
      )}

      <div className="in-bottom">
        {!hub ? (
          <div className="in-run" aria-hidden="true"><b key={run} style={{ animationDuration: `${LEN[mode as Exclude<Mode, "hub">]}ms` }} /></div>
        ) : <span />}
        {hub ? (
          <span className="in-credit">
            Photos <a href={PHOTOS[0].page} target="_blank" rel="noreferrer">{PHOTOS[0].author}</a>, <a href={PHOTOS[1].page} target="_blank" rel="noreferrer">{PHOTOS[1].author}</a>, <a href={PHOTOS[2].page} target="_blank" rel="noreferrer">{PHOTOS[2].author}</a> · CC BY-SA 4.0, Wikimedia Commons · carte © Esri, Maxar, données RifAccess
          </span>
        ) : credit ? (
          <a className="in-credit" href={credit.page} target="_blank" rel="noreferrer">{credit.place} · Photo {credit.author}, CC BY-SA 4.0, Wikimedia Commons</a>
        ) : (
          <span className="in-credit">Imagerie satellite © Esri, Maxar · relief Mapzen/AWS · données RifAccess</span>
        )}
      </div>

      <div className={`in-veil${veil ? " on" : ""}`} aria-hidden="true" />
    </div>
  );
}
