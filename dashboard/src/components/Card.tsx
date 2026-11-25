"use client";
import type { ReactNode } from "react";
import { useEffect } from "react";
import { CONFIG, type Season } from "@/lib/config";
import { CONF_COLOR, fmt, reasonCodes, reasons, SEASON_NAME } from "@/lib/format";
import { closeCard, openCommuneList, selectCommune, setState, useUI } from "@/lib/store";
import type { Commune, DataBundle, Village } from "@/lib/types";
import { I } from "./icons";

const num = (x: unknown): number | null => (x == null ? null : Number(x));

/** One compact row: icon · label · value (red + ⚠ when flagged; grey when not computed for the season). */
function TimeRow({ icon, label, value, sub, flagged, na = false }: { icon: ReactNode; label: string; value: number | null; sub?: string | null; flagged: boolean; na?: boolean }) {
  return (
    <div className={`row${flagged ? " flag" : ""}${na ? " na" : ""}`}>
      {icon}
      <span className="rl">{label}{sub && <small>{sub}</small>}</span>
      <b>{value == null ? "–" : `${fmt(value)} min`}{flagged ? " ⚠" : ""}</b>
    </div>
  );
}

function ConfBadge({ v }: { v: Village }) {
  const c = CONF_COLOR[v.geolocation_confidence];
  const lbl = (CONFIG.confidenceLabels[v.geolocation_confidence] || v.geolocation_confidence).toLowerCase();
  return <span className="conf" style={{ color: c }}><i style={{ background: c }} />confiance {lbl}</span>;
}

function RegionalCard({ v }: { v: Village }) {
  return (
    <>
      <h2 dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</h2>
      <div className="sub">{v.commune_name_fr} · province {v.province} · {fmt(v.population)} hab.</div>
      <div className="badges"><span className="badge" style={{ background: "#64748b" }}>Hors pilote</span><ConfBadge v={v} /></div>
      <div className="rows">
        <TimeRow icon={I.health} label="Centre de santé ❄" value={num(v.m1_pred_winter_min)} flagged={false}
          sub={`estimation du modèle · fourchette ${fmt(Math.max(0, v.m1_p10_winter_min ?? 0))}–${fmt(v.m1_q90_winter_min)} min`} />
      </div>
      <div className="warnbox">Prédit par le modèle (M1 régional), pas calculé sur le réseau routier. Ce modèle sert au repérage : il classe mal les douars entre eux (R² 0,04 hors pilote). Le score d&apos;isolement n&apos;existe que dans le pilote Chefchaouen.</div>
      <div className="src">Source : API RifAccess (table r1_m1_tth, étape 14).</div>
    </>
  );
}

const CONF_TEXT: Record<string, string> = { high: "Position fiable", medium: "Position à vérifier", low: "Position peu fiable" };

/** 127 -> "2 h 07", 45 -> "45 min". */
const hm = (min: number) => {
  if (min < 60) return `${fmt(min)} min`;
  const h = Math.floor(min / 60), m = Math.round(min % 60);
  return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
};

/** Level + score gauge 0–100 with a marker. */
function ScoreGauge({ v, season }: { v: Village; season: Season }) {
  const score = Math.max(0, Math.min(100, v.isolation_score_winter ?? 0));
  return (
    <div className="score">
      <div className="score-head">
        <b style={{ color: v.level.color }}>{v.level.label}</b>
        <span className="score-num">isolement {fmt(v.isolation_score_winter)} / 100{season !== "winter" ? " (hiver)" : ""}</span>
      </div>
      <div className="gauge" role="img" aria-label={`Score d'isolement ${fmt(score)} sur 100 : 0 accessible, 100 très isolé`}
        title="Score d'isolement en hiver : 0 = accessible, 15 = à surveiller, 50 et plus = très isolé">
        <div className="gauge-mk" style={{ left: `${score}%` }} />
      </div>
    </div>
  );
}

/** One service as a small tile: time (green = within threshold, red = beyond, grey = not computed for the season). */
function Tile({ x, season, m1 }: { x: Service; season: Season; m1?: string }) {
  const cls = x.missing ? "na" : x.over ? "ko" : "okk";
  const title = x.missing
    ? `${x.label} : ${SEASON_NAME[season]} non calculé · valeur d'hiver ${fmt(x.winter)} min`
    : `${x.label} : ${fmt(x.value)} min ${season === "winter" ? "en hiver" : `en ${SEASON_NAME[season]} (hiver ${fmt(x.winter)} min)`} · seuil ${fmt(x.threshold)} min`;
  const shown = x.missing ? x.winter : x.value;
  return (
    <div className={`tile ${cls}`} title={title}>
      <span className="tv">{shown == null ? "–" : hm(shown)}{x.missing ? <small> hiver</small> : null}</span>
      <span className="tl">{x.icon}{x.short}</span>
      {m1 && <span className="tm">M1 {m1}</span>}
    </div>
  );
}

interface Service { label: string; short: string; icon: ReactNode; field: string; value: number | null; winter: number | null; missing: boolean; over: boolean; threshold?: number }

function VillageCard({ v, season, data }: { v: Village; season: Season; data: DataBundle }) {
  const codes = reasonCodes(v.reasons_winter);
  const p10 = Math.max(0, v.m1_p10_winter_min ?? 0);
  const summer = season === "summer", severe = season === "severe", winter = !summer && !severe;

  // Time of one service for the selected season (null = not computed for that season), compared with its threshold.
  const svc = (label: string, short: string, icon: ReactNode, field: string, thrKey: string): Service => {
    const win = num(v[`time_${field}_winter_min`]);
    const val = summer ? num(v[`time_${field}_summer_min`]) : severe ? num(v[`time_${field}_severe_min`]) : win;
    const missing = !winter && val == null;
    const threshold = CONFIG.method.thresholds[thrKey];
    const over = !missing && threshold != null && val != null && val > threshold;
    return { label, short, icon, field, value: missing ? null : val, winter: win, missing, over, threshold };
  };
  const services = [
    svc("Centre de santé", "Santé", I.health, "health", "health_centre"),
    svc("Hôpital", "Hôpital", I.hosp, "hospital", "hospital"),
    svc("École primaire", "École", I.school, "primary_school", "primary_school"),
    svc("Collège", "Collège", I.college, "college", "college"),
    svc("Route goudronnée (à pied)", "Route", I.road, "road", "road"),
  ];
  const L = data.legs.get(v.douar_code);
  const walk = num(summer ? L?.walk_summer_min : L?.walk_winter_min), drive = num(summer ? L?.drive_summer_min : L?.drive_winter_min);
  const showLegs = !severe && walk != null && drive != null;

  // Reasons that the tiles do not already show.
  const extra = reasons(codes.filter((c) => c.startsWith("no_paved_road")).join(";"));
  const commune = data.communeByCode.get(v.commune_code);
  const note = (winter ? "Temps en hiver (calcul SIG, étape 05)" : `Temps en ${SEASON_NAME[season]} (moteur d'accès, étape 05)`)
    + ". Vert = dans le seuil du service, rouge = au-delà, gris = non calculé pour cette saison (valeur d'hiver affichée)."
    + " Seuils : centre de santé 60 min, hôpital 120 min, école 30 min, collège 60 min, route goudronnée 30 min à pied."
    + (winter ? " M1 = estimation du modèle, fourchette à 80 %." : "")
    + " Marche = jusqu'à la piste ou route la plus proche, puis trajet en véhicule.";

  return (
    <>
      <h2 dir="rtl" lang="ar">{v.douar_name_ar}</h2>
      <div className="sub">{v.commune_name_fr} · {fmt(v.population)} hab.{v.share_60_plus == null ? "" : ` · ${fmt(v.share_60_plus)} % ≥ 60 ans`}</div>
      <ScoreGauge v={v} season={season} />
      {v.geolocation_confidence === "low" && <div className="warnbox">Position peu fiable : ne pas décider sur ce douar seul.</div>}
      <div className="tiles">
        {services.map((x, i) => (
          <Tile key={x.field} x={x} season={season} m1={i === 0 && winter ? `${fmt(p10)}–${fmt(v.m1_q90_winter_min)}` : undefined} />
        ))}
      </div>
      {showLegs && (
        <div className="legs1" title="Trajet vers le centre de santé : marche selon la pente jusqu'au réseau routier, puis véhicule">
          <span>Santé :</span>
          <div className="legbar"><i className="walk" style={{ width: `${(100 * walk!) / (walk! + drive! || 1)}%` }} /><i className="drive" style={{ width: `${(100 * drive!) / (walk! + drive! || 1)}%` }} /></div>
          <span>🚶 {hm(walk!)} + 🚗 {hm(drive!)}</span>
        </div>
      )}
      {extra.length > 0 && <div className="extra">{extra.join(" · ")}</div>}
      <div className="card-foot">
        <span className="conf" style={{ color: CONF_COLOR[v.geolocation_confidence] }}>
          <i style={{ background: CONF_COLOR[v.geolocation_confidence] }} />{CONF_TEXT[v.geolocation_confidence] ?? v.geolocation_confidence}
        </span>
        <span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span>
      </div>
      <button className="btn" onClick={() => selectCommune(v.commune_code)}>
        {v.commune_name_fr}{commune ? ` · priorité ${commune.r1_priority_rank}/${data.communes.length}` : ""} →
      </button>
    </>
  );
}

/** Health-centre coverage of one commune for one season, rebuilt from its douars (population-weighted). */
function communeSeason(vs: Village[], season: Season) {
  const field = `time_health_${season}_min`, t = CONFIG.thresholdMin;
  const known = vs.filter((v) => v[field] != null);
  const pop = known.reduce((s, v) => s + (v.population || 0), 0);
  const within = known.filter((v) => (v[field] as number) <= t).reduce((s, v) => s + (v.population || 0), 0);
  const mean = pop ? known.reduce((s, v) => s + (v.population || 0) * (v[field] as number), 0) / pop : null;
  return {
    pct: pop ? (100 * within) / pop : null, within, beyond: pop - within, mean,
    douarsBeyond: known.filter((v) => (v[field] as number) > t).length, missing: vs.length - known.length,
  };
}

function CommuneCard({ c, data, season }: { c: Commune; data: DataBundle; season: Season }) {
  const vs = data.villages.filter((v) => v.commune_code === c.commune_code);
  const S = communeSeason(vs, season);
  const t = CONFIG.thresholdMin;
  const pct = S.pct ?? 0;
  const when = season === "summer" ? "en été" : season === "severe" ? "par neige forte" : "en hiver";
  const note = `Calculé à partir des ${fmt(vs.length)} douars de la commune, pondéré par la population. Seuil : ${t} min jusqu'au centre de santé le plus proche.`
    + (S.missing ? ` ${fmt(S.missing)} douar${S.missing > 1 ? "s" : ""} sans temps calculé ${when} (non compté${S.missing > 1 ? "s" : ""}).` : "")
    + " Priorité R1 : classement des communes par l'équipe (population au-delà du seuil en hiver).";
  return (
    <>
      <h2 className="cc-name">{c.commune_name_fr}</h2>
      <div className="cc-sub"><span className="cc-prio">priorité {c.r1_priority_rank} / {data.communes.length}</span><span className="sub">{fmt(c.population)} hab. · {fmt(c.douars)} douars</span></div>
      <div className="cc-big"><b>{fmt(S.pct)} %</b><span>des habitants à moins de {t === 60 ? "1 h" : `${t} min`} d&apos;un centre de santé, {when}</span></div>
      <div className="cc-bar"><i style={{ width: `${pct}%`, background: "#2ea078" }} /><i style={{ width: `${100 - pct}%`, background: "#c81e32" }} /></div>
      <div className="cc-lab"><span>{fmt(S.within)} à moins de 1 h</span><span style={{ color: "#c81e32" }}>{fmt(S.beyond)} au-delà</span></div>
      <div className="cc-kv">
        <div><b>{S.mean == null ? "–" : hm(S.mean)}</b><span>temps moyen</span></div>
        <div><b>{fmt(S.douarsBeyond)}</b><span>{S.douarsBeyond > 1 ? "douars" : "douar"} au-delà de 1 h</span></div>
        <div><b>{fmt(c.pct_douars_high_confidence)} %</b><span>position fiable</span></div>
      </div>
      <div className="card-foot">
        <span className="sub">{S.missing ? `${fmt(S.missing)} douar${S.missing > 1 ? "s" : ""} non calculé${S.missing > 1 ? "s" : ""} ${when}` : "Moyennes pondérées par la population"}</span>
        <span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span>
      </div>
      <button className="btn" onClick={() => openCommuneList(c.commune_code)}>Voir les {fmt(c.douars)} douars →</button>
    </>
  );
}

export default function Card() {
  const data = useUI((s) => s.data)!;
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const season = useUI((s) => s.season);
  const open = useUI((s) => s.cardOpen);
  const v = selected ? data.byCode.get(selected) : undefined;
  const c = !v && commune ? data.communeByCode.get(commune) : undefined;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") closeCard(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  if (!v && !c) return null;

  // Folded: a small chip with the name and the key figure; click to open the full card.
  if (!open) {
    return (
      <section className="glass card mini" id="card">
        <button className="mini-btn" aria-expanded={false} onClick={() => setState({ cardOpen: true })}>
          {v ? (
            <>
              <span className="cdot" style={{ background: v.regional ? "#64748b" : v.level.color }} />
              <span dir="rtl" lang="ar" className="ar">{v.douar_name_ar || v.douar_code}</span>
              {v.regional ? <span className="muted">· hors pilote</span> : <b style={{ color: v.level.color }}>· {fmt(v.isolation_score_winter)}/100</b>}
            </>
          ) : (
            <>{c!.commune_name_fr} <span className="muted">· priorité {c!.r1_priority_rank}/{data.communes.length}</span></>
          )}
          <span className="chev">▾</span>
        </button>
      </section>
    );
  }

  return (
    <section className="glass card" id="card">
      <button className="close" aria-label="Fermer" onClick={closeCard}>✕</button>
      <button className="fold" aria-label="Réduire" title="Réduire" onClick={() => setState({ cardOpen: false })}>▴</button>
      {v ? (v.regional ? <RegionalCard v={v} /> : <VillageCard v={v} season={season} data={data} />) : <CommuneCard c={c!} data={data} season={season} />}
    </section>
  );
}
