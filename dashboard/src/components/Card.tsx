"use client";
import type { ReactNode } from "react";
import { useEffect } from "react";
import { CONFIG, type Season } from "@/lib/config";
import { CONF_COLOR, fmt, reasonCodes, reasons, SEASON_NAME } from "@/lib/format";
import { useRouter } from "next/navigation";
import { prefetchRoute } from "@/lib/routes";
import { closeCard, selectCommune, setState, showRoute, useUI } from "@/lib/store";
import type { Commune, DataBundle, RouteKind, Village } from "@/lib/types";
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
      <div className="badges"><span className="badge" style={{ background: "#64748b" }}>Hors analyse R1</span><ConfBadge v={v} /></div>
      <div className="rows">
        <TimeRow icon={I.health} label="Centre de santé ❄" value={num(v.m1_pred_winter_min)} flagged={false}
          sub={`estimation du modèle · fourchette ${fmt(Math.max(0, v.m1_p10_winter_min ?? 0))}–${fmt(v.m1_q90_winter_min)} min`} />
      </div>
      <div className="warnbox">Prédit par le modèle M1 pooled TTH, pas calculé sur le réseau routier. Ce modèle sert au repérage : il ne remplace pas le temps SIG. Le score d&apos;isolement n&apos;existe que pour les douars localisés.</div>
      <div className="src">Source : API RifAccess{v.prediction_source === "m1_cv" ? " (modèle M1, validation croisée)" : " (modèle M1 régional, table r1_m1_tth, étape 14)"}.</div>
    </>
  );
}

const CONF_TEXT: Record<string, string> = { high: "Position fiable", medium: "Position à vérifier", unlocated: "Sans coordonnées", low: "Position peu fiable (ancien)" };

/** 127 -> "2 h 07", 45 -> "45 min". */
const hm = (min: number) => {
  if (min < 60) return `${fmt(min)} min`;
  const t = Math.round(min), h = Math.floor(t / 60), m = t % 60; // round first: 119.7 min → 2 h, not "1 h 60"
  return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
};

/** Level + EARI gauge 0–100 (team's display index, D-026), with rank, top-20 % flag and the old score as reference. */
function ScoreGauge({ v, season, total }: { v: Village; season: Season; total: number }) {
  const hasEari = v.eari != null;
  const val = hasEari ? v.eari! : v.isolation_score_winter ?? 0;
  const pos = Math.max(0, Math.min(100, val));
  const st = CONFIG.indicators[hasEari ? "eari" : "score"].stops, c = CONFIG.rampColors;
  const ramp = `linear-gradient(90deg,${c[0]} ${st[0]}%,${c[1]} ${st[1]}%,${c[2]} ${st[2]}%,${c[3]} ${st[3]}%)`;
  const winterTag = season !== "winter" ? " (hiver)" : "";
  return (
    <div className="score">
      <div className="score-head">
        <b style={{ color: v.level.color }}>{v.level.label}</b>
        <span className="score-num">
          {hasEari ? <>EARI {fmt(v.eari)} / 100{(v.regional_eari_rank ?? v.eari_rank) != null ? ` · rang TTH ${fmt(v.regional_eari_rank ?? v.eari_rank)} / ${fmt(total)}` : ""}</> : <>isolement {fmt(v.isolation_score_winter)} / 100</>}{winterTag}
        </span>
      </div>
      <div className="gauge" style={{ background: ramp }} role="img" aria-label={`${hasEari ? "Indice EARI" : "Score d'isolement"} ${fmt(val)} sur 100 : 0 accessible, 100 très isolé`}
        title={hasEari ? "Indice EARI (hiver) : accès aux 5 services, effet de la saison et capacité des centres, amplifié par la vulnérabilité. 0 = accessible, 100 = très isolé." : "Score d'isolement en hiver : 0 = accessible, 100 = très isolé"}>
        <div className="gauge-mk" style={{ left: `${pos}%` }} />
      </div>
      {hasEari && (
        <div className="gauge-ref">
          <span>{v.eari_top20 === 1 ? "Top 20 % des plus isolés" : ""}</span>
        </div>
      )}
    </div>
  );
}

/** "Services accessibles 2 / 5" (team's service_bundle, winter, policy thresholds). */
function Bundle({ n, season }: { n: number; season: Season }) {
  return (
    <div className="bundle" title="Nombre de services essentiels (centre de santé, hôpital, école, collège, route) dans leur seuil, en hiver — calcul de l'équipe">
      <span>Services accessibles{season !== "winter" ? " (hiver)" : ""}</span>
      <span className="bdots">{[0, 1, 2, 3, 4].map((i) => <i key={i} className={i < n ? "on" : ""} />)}</span>
      <b>{fmt(n)} / 5</b>
    </div>
  );
}

/** School EARI (contract 1.4.0, official schools): one line with a mini bar, rank and the school equity group. */
function SchoolEari({ v, total }: { v: Village; total: number }) {
  const e = v.school_eari as number, st = CONFIG.indicators.school_eari.stops, c = CONFIG.rampColors;
  const col = e >= st[3] ? c[3] : e >= st[2] ? c[2] : e >= st[1] ? c[1] : c[0];
  const title = "Indice EARI école (hiver) : accès à l'école primaire officielle la plus proche de la province, effet de la saison, "
    + "amplifié par la part d'enfants. 0 = école proche, 100 = école très difficile d'accès."
    + (v.nearest_primary_school_name ? ` École la plus proche : ${v.nearest_primary_school_name}.` : "");
  return (
    <div className="sch" title={title}>
      <span className="sch-l">🏫 EARI école</span>
      <span className="sch-bar"><i style={{ width: `${Math.max(3, Math.min(100, e))}%`, background: col }} /></span>
      <b style={{ color: col }}>{fmt(e)}</b>
      <span className="sch-r">{(v.regional_school_eari_rank ?? v.school_eari_rank) != null ? `rang TTH ${fmt(v.regional_school_eari_rank ?? v.school_eari_rank)} / ${fmt(total)}` : ""}{v.school_eari_top20 === 1 ? " · top 20 %" : ""}</span>
      {v.school_equity_intersection === 1 && (
        <span className="sch-dd" title="Groupe d'équité école de l'équipe : des enfants de 7–12 ans ET un EARI école élevé (35 douars, 1 653 enfants). C'est le groupe ❤ des scénarios école.">◆ enfants en double désavantage</span>
      )}
    </div>
  );
}

/** One service as a small tile: time (green = within threshold, red = beyond, grey = not computed for the season). */
function Tile({ x, season, m1 }: { x: Service; season: Season; m1?: string }) {
  const cls = x.missing ? "na" : x.over ? "ko" : "okk";
  const title = x.missing
    ? `${x.label} : ${SEASON_NAME[season]} non calculé · valeur d'hiver ${fmt(x.winter)} min`
    : `${x.label} : ${fmt(x.value)} min ${season === "winter" ? "en hiver" : `en ${SEASON_NAME[season]} (hiver ${fmt(x.winter)} min)`} · seuil ${fmt(x.threshold)} min${x.note ? ` · ${x.note}` : ""}`;
  const shown = x.missing ? x.winter : x.value;
  return (
    <div className={`tile ${cls}`} title={title}>
      <span className="tv">{shown == null ? "–" : hm(shown)}{x.missing ? <small> hiver</small> : null}</span>
      <span className="tl">{x.icon}{x.short}</span>
      {m1 && <span className="tm">M1 {m1}</span>}
    </div>
  );
}

interface Service { label: string; short: string; icon: ReactNode; field: string; value: number | null; winter: number | null; missing: boolean; over: boolean; threshold?: number; note?: string }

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
    { ...svc("École primaire", "École", I.school, "primary_school", "primary_school"),
      note: v.nearest_primary_school_name ? `école officielle la plus proche : ${v.nearest_primary_school_name}` : undefined },
    svc("Collège", "Collège", I.college, "college", "college"),
    svc("Route goudronnée (à pied)", "Route", I.road, "road", "road"),
  ];
  const L = data.legs.get(v.douar_code);
  const walk = num(summer ? L?.walk_summer_min : L?.walk_winter_min), drive = num(summer ? L?.drive_summer_min : L?.drive_winter_min);
  const showLegs = !severe && walk != null && drive != null;
  const route = useUI((s) => s.route);
  const routeActive = (kind: RouteKind) => route?.douar === v.douar_code && route.kind === kind;
  const routeAvailable = !v.province || v.province === "Chefchaouen";
  const routeHover = (kind: RouteKind) => ({
    onMouseEnter: () => { if (routeAvailable) prefetchRoute(kind); },
    onFocus: () => { if (routeAvailable) prefetchRoute(kind); },
  });

  // Reasons that the tiles do not already show.
  const extra = reasons(codes.filter((c) => c.startsWith("no_paved_road")).join(";"));
  const commune = data.communeByCode.get(v.commune_code);
  const communeRank = commune?.regional_priority_rank ?? commune?.r1_priority_rank ?? null;
  const communeTotal = commune?.regional_priority_rank != null ? data.communes.length : commune ? data.communes.filter((x) => x.province === commune.province).length : 0;
  const abis = data.villages.map((x) => x.abi_per_capita).filter((x): x is number => x != null).sort((p, q) => p - q);
  const abiMedian = abis.length ? abis[Math.floor(abis.length / 2)] : null;
  const hw = num(v.time_health_winter_min), hsu = num(v.time_health_summer_min);
  const gap = hw != null && hsu != null ? hw - hsu : null;
  const parts = v.eari != null
    ? ` EARI : déficit d'accès ${fmt(100 * (v.access_deficit ?? 0))} %, pénalité de saison ${fmt(100 * (v.seasonal_penalty ?? 0))} %, écart de capacité ${fmt(100 * (v.capacity_gap ?? 0))} % (centre proche chargé), amplifié par la vulnérabilité. Niveau : Très isolé = EARI ≥ 50, Isolé = top 20 %, À surveiller = EARI ≥ 20.`
    : "";
  const note = (winter ? "Temps en hiver (calcul SIG, étape 05)" : `Temps en ${SEASON_NAME[season]} (moteur d'accès, étape 05)`)
    + ". Vert = dans le seuil du service, rouge = au-delà, gris = non calculé pour cette saison (valeur d'hiver affichée)."
    + " Seuils : centre de santé 60 min, hôpital 120 min, école 30 min, collège 60 min, route goudronnée 30 min à pied."
    + (winter ? " M1 = estimation du modèle, fourchette à 80 %." : "")
    + " Marche = jusqu'à la piste ou route la plus proche, puis trajet en véhicule." + parts;

  return (
    <>
      <h2 dir="rtl" lang="ar">{v.douar_name_ar}</h2>
      <div className="sub">{v.commune_name_fr} · {fmt(v.population)} hab.{v.share_60_plus == null ? "" : ` · ${fmt(v.share_60_plus)} % ≥ 60 ans`}</div>
      {v.equity_intersection === 1 && (
        <div className="dd-badge" title="Groupe d'équité de l'équipe : vulnérabilité élevée ET EARI élevé (37 douars, 12 807 hab.). C'est le groupe « vulnérables » des scénarios santé.">
          ◆ Double désavantage : vulnérable et très isolé
        </div>
      )}
      <ScoreGauge v={v} season={season} total={data.villages.length} />
      {v.school_eari != null && <SchoolEari v={v} total={data.villages.length} />}
      {v.service_bundle != null && <Bundle n={v.service_bundle} season={season} />}
      {v.geolocation_confidence === "unlocated" && <div className="warnbox">Sans coordonnées : douar conservé dans l&apos;inventaire, mais non cartographiable et sans indicateur d&apos;accès.</div>}
      <div className="tiles">
        {services.map((x, i) => (
          <Tile key={x.field} x={x} season={season} m1={i === 0 && winter ? `${fmt(p10)}–${fmt(v.m1_q90_winter_min)}` : undefined} />
        ))}
      </div>
      <div className="trajet">
        <div className="trajet-head">
          <span className="trajet-l">Trajet réel</span>
          <span className="trajet-sub">marche + véhicule · {SEASON_NAME[season]}</span>
        </div>
        <div className="trajet-btns">
          <button type="button" className={`trajet-btn${routeActive("hospital") ? " on" : ""}`}
            aria-pressed={routeActive("hospital")} disabled={!routeAvailable} onClick={() => showRoute(v.douar_code, "hospital")} {...routeHover("hospital")}
            title={routeAvailable ? "Tracer sur la carte l'itinéraire vers l'hôpital le plus proche (marche jusqu'à la route, puis véhicule)" : "Itinéraire détaillé disponible sur le pilote Chefchaouen"}>
            {I.hosp}Hôpital
          </button>
          <button type="button" className={`trajet-btn${routeActive("health") ? " on" : ""}`}
            aria-pressed={routeActive("health")} disabled={!routeAvailable} onClick={() => showRoute(v.douar_code, "health")} {...routeHover("health")}
            title={routeAvailable ? "Tracer sur la carte l'itinéraire vers le centre de santé le plus proche (marche jusqu'à la route, puis véhicule)" : "Itinéraire détaillé disponible sur le pilote Chefchaouen"}>
            {I.health}Santé
          </button>
          <button type="button" className={`trajet-btn${routeActive("school") ? " on" : ""}`}
            aria-pressed={routeActive("school")} disabled={!routeAvailable} onClick={() => showRoute(v.douar_code, "school")} {...routeHover("school")}
            title={routeAvailable ? "Tracer sur la carte l'itinéraire vers l'école primaire officielle la plus proche (marche jusqu'à la route, puis véhicule)" : "Itinéraire détaillé disponible sur le pilote Chefchaouen"}>
            {I.school}École
          </button>
        </div>
        <p className="trajet-hint">{routeAvailable ? "Cliquez pour tracer l'itinéraire sur la carte. Les temps suivent la saison choisie." : "Itinéraire détaillé disponible sur le pilote Chefchaouen ; la mesure de distance reste disponible partout."}</p>
      </div>
      {showLegs && (
        <div className="legs1" title="Trajet vers le centre de santé : marche selon la pente jusqu'au réseau routier, puis véhicule">
          <span>Santé :</span>
          <div className="legbar"><i className="walk" style={{ width: `${(100 * walk!) / (walk! + drive! || 1)}%` }} /><i className="drive" style={{ width: `${(100 * drive!) / (walk! + drive! || 1)}%` }} /></div>
          <span>🚶 {hm(walk!)} + 🚗 {hm(drive!)}</span>
        </div>
      )}
      {v.abi_per_capita != null && (
        <div className="burden" title={`Fardeau d'accès (hypothèse de l'équipe) : temps de trajet cumulé vers les services sur une année. Total du douar : ${fmt(v.abi_total)} heures-personnes par an. Médiane régionale : ${fmt(abiMedian)} h par habitant.`}>
          ⏱ <b>≈ {fmt(v.abi_per_capita, v.abi_per_capita < 10 ? 1 : 0)} h</b> de trajet par an et par habitant <span className="muted">(hypothèse)</span>
        </div>
      )}
      {gap != null && (
        <div className="season-gap" title="Écart de temps jusqu'au centre de santé entre l'hiver (modéré) et l'été — composante « saison » de l'EARI">
          {gap >= 1 ? <>❄ Hiver : <b>+{hm(gap)}</b> vers le centre de santé par rapport à l&apos;été</> : <>Même temps en hiver et en été vers le centre de santé</>}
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
        {v.commune_name_fr}{communeRank != null ? ` · priorité ${communeRank}/${communeTotal}` : ""} →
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
  const router = useRouter();
  const vs = data.villages.filter((v) => v.commune_code === c.commune_code);
  const communeRank = c.regional_priority_rank ?? c.r1_priority_rank;
  const communeTotal = c.regional_priority_rank != null ? data.communes.length : data.communes.filter((x) => x.province === c.province).length;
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
      <div className="cc-sub"><span className="cc-prio">priorité {communeRank ?? "–"} / {communeTotal}</span><span className="sub">{fmt(c.population)} hab. · {fmt(c.douars)} douars{c.province ? ` · ${c.province}` : ""}</span></div>
      <div className="cc-big"><b>{fmt(S.pct)} %</b><span>des habitants à moins de {t === 60 ? "1 h" : `${t} min`} d&apos;un centre de santé, {when}</span></div>
      <div className="cc-bar"><i style={{ width: `${pct}%`, background: "#2ea078" }} /><i style={{ width: `${100 - pct}%`, background: "#c81e32" }} /></div>
      <div className="cc-lab"><span>{fmt(S.within)} à moins de 1 h</span><span style={{ color: "#c81e32" }}>{fmt(S.beyond)} au-delà</span></div>
      <div className="cc-kv">
        <div><b>{S.mean == null ? "–" : hm(S.mean)}</b><span>temps moyen</span></div>
        <div><b>{fmt(S.douarsBeyond)}</b><span>{S.douarsBeyond > 1 ? "douars" : "douar"} au-delà de 1 h</span></div>
        <div><b>{fmt(c.pct_douars_high_confidence)} %</b><span>position fiable</span></div>
      </div>
      {c.mean_vulnerability_pct != null && (
        <div className="cc-vul" title="Moyenne de l'indice de vulnérabilité des douars de la commune (percentile composite de l'équipe : 0 = peu vulnérable, 100 = très vulnérable)">
          <span>❤ Vulnérabilité moyenne</span>
          <span className="cc-vbar"><i style={{ width: `${Math.round(100 * c.mean_vulnerability_pct)}%` }} /></span>
          <b>{fmt(100 * c.mean_vulnerability_pct)} / 100</b>
        </div>
      )}
      {(c.equity_intersection_douars != null || c.mean_eari != null) && (
        <div className="cc-eq">
          {c.mean_eari != null && <span title="EARI moyen pondéré par la population (indice de priorité de l'équipe)">EARI moyen <b>{fmt(c.mean_eari)}</b></span>}
          {c.equity_intersection_douars != null && (
            <span className={c.equity_intersection_douars ? "dd" : ""} title="Douars à la fois très vulnérables et très isolés (EARI) — groupe d'équité des scénarios santé">
              ◆ {fmt(c.equity_intersection_douars)} douar{c.equity_intersection_douars > 1 ? "s" : ""} en double désavantage{c.equity_intersection_douars ? ` (${fmt(c.equity_intersection_population)} hab.)` : ""}
            </span>
          )}
          {c.mean_school_eari != null && <span title="EARI école moyen pondéré par la population (écoles officielles de la province)">🏫 EARI école moyen <b>{fmt(c.mean_school_eari)}</b></span>}
          {!!c.school_equity_intersection_douars && (
            <span className="dd" title="Douars avec beaucoup d'enfants ET une école très difficile d'accès (EARI école) — groupe d'équité des scénarios école">
              ◆ {fmt(c.school_equity_intersection_douars)} douar{c.school_equity_intersection_douars > 1 ? "s" : ""} école en double désavantage ({fmt(c.school_equity_intersection_population)} hab.)
            </span>
          )}
        </div>
      )}
      <div className="card-foot">
        <span className="sub">{S.missing ? `${fmt(S.missing)} douar${S.missing > 1 ? "s" : ""} non calculé${S.missing > 1 ? "s" : ""} ${when}` : "Moyennes pondérées par la population"}</span>
        <span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span>
      </div>
      <button className="btn" onClick={() => { setState((s) => ({ list: { ...s.list, commune: c.commune_code } })); router.push("/douars"); }}>Voir les {fmt(c.douars)} douars →</button>
    </>
  );
}

function PlaceContent({ v, c, data, season }: { v?: Village; c?: Commune; data: DataBundle; season: Season }) {
  if (v) return v.regional ? <RegionalCard v={v} /> : <VillageCard v={v} season={season} data={data} />;
  if (c) return <CommuneCard c={c} data={data} season={season} />;
  return null;
}

function useSelectedPlace() {
  const data = useUI((s) => s.data)!;
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const season = useUI((s) => s.season);
  const v = selected ? data.byCode.get(selected) : undefined;
  const c = !v && commune ? data.communeByCode.get(commune) : undefined;
  return { data, v, c, season };
}

/** The douar / commune details without the floating-card chrome, for the map dock. */
export function PlaceDetails() {
  const { data, v, c, season } = useSelectedPlace();
  if (!v && !c) return null;
  return <div className="card place-inline"><PlaceContent v={v} c={c} data={data} season={season} /></div>;
}

export default function Card() {
  const { data, v, c, season } = useSelectedPlace();
  const open = useUI((s) => s.cardOpen);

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
              {v.regional ? <span className="muted">· hors analyse R1</span> : <b style={{ color: v.level.color }}>· {v.eari != null ? `EARI ${fmt(v.eari)}` : `${fmt(v.isolation_score_winter)}/100`}</b>}
            </>
          ) : (
            <>{c!.commune_name_fr} <span className="muted">· priorité {c!.regional_priority_rank ?? c!.r1_priority_rank ?? "–"}/{c!.regional_priority_rank != null ? data.communes.length : data.communes.filter((x) => x.province === c!.province).length}</span></>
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
      <PlaceContent v={v} c={c} data={data} season={season} />
    </section>
  );
}
