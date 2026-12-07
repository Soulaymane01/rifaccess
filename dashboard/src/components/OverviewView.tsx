"use client";
// Dashboard (landing page): a read-only overview of the pilot, from the
// province headline figures down to the health, school and investment blocks.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CONFIG } from "@/lib/config";
import { fmt, fmtHours, fmtMAD, SEASON_ICON, SEASON_NAME, sum } from "@/lib/format";
import { selectCommune, setState, useUI } from "@/lib/store";
import MiniMap from "./MiniMap";
import Services from "./Services";

type PlanSnap = {
  sites?: number;
  coverage_gain_pp?: number;
  people_reached?: number;
  vulnerable_newly_covered?: number;
  selected_site_ids?: string;
};
type SchoolSnap = {
  coverage_gain_pp?: number;
  children_reached?: number;
  vulnerable_children_newly_covered?: number;
  selected_site_ids?: string;
};

const SEASON_COLOR = { summer: "#fbbf24", winter: "#f97316", severe: "#dc2626" } as const;
const SEASONS = ["summer", "winter", "severe"] as const;
const PLAN_ORDER = ["efficient", "balanced", "equity_first"] as const;

function dateLabel(iso: string | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" });
}

export default function OverviewView() {
  const data = useUI((s) => s.data)!;
  const router = useRouter();
  const t = CONFIG.thresholdMin;

  const h = (data.manifest.headline ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const villages = data.villages;
  const located = villages.filter((v) => v.geolocation_confidence !== "unlocated");
  const totalDouars = Number(h.r1_douars_total ?? villages.length);
  const locatedDouars = Number(h.r1_douars_located ?? located.length);
  const unlocatedDouars = Number(h.r1_douars_unlocated ?? Math.max(0, totalDouars - locatedDouars));
  const totalPop = Number(h.r1_population_total ?? sum(villages.map((v) => v.population)));
  const unlocatedPop = Number(h.r1_population_unlocated ?? Math.max(0, totalPop - sum(located.map((v) => v.population))));
  const locatedPop = Math.max(0, totalPop - unlocatedPop);
  const unlocatedPct = totalPop ? (100 * unlocatedPop) / totalPop : null;

  // Contract headline, with a fallback to the detailed times if a summary is missing.
  const sev = data.severeSummary;
  const beyondOf = (season: (typeof SEASONS)[number]) => {
    const fromSummary = sev?.pop_beyond_60?.[season];
    if (fromSummary != null) return Number(fromSummary);
    return sum(located.filter((v) => Number(v[`time_health_${season}_min`]) > t).map((v) => v.population));
  };
  const beyond = { summer: beyondOf("summer"), winter: beyondOf("winter"), severe: beyondOf("severe") };
  const maxBeyond = Math.max(beyond.summer, beyond.winter, beyond.severe, 1);
  const pctLocated = (n: number) => (locatedPop ? (100 * n) / locatedPop : null);
  const hospital = sev?.hospital_beyond_120;
  const abi = sum(located.map((v) => v.abi_total));

  const eari = (h.r1_eari ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const eqDouars = Number(eari.equity_intersection_douars ?? located.filter((v) => v.equity_intersection === 1).length);
  const eqPop = Number(eari.equity_intersection_population ?? sum(located.filter((v) => v.equity_intersection === 1).map((v) => v.population)));
  const top20 = Number(eari.top20_douars ?? located.filter((v) => v.eari_top20 === 1).length);

  const school = (h.school ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const schoolEq = (h.r1_school_eari ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const schoolThreshold = CONFIG.scenarios.school.defaults.threshold;
  const schoolCoverage = school.baseline_primary_age_coverage_30min_pct ?? null;
  const schoolBeyond = school.children_beyond_30min ?? null;
  const schoolEqDouars = Number(schoolEq.equity_intersection_douars ?? located.filter((v) => v.school_equity_intersection === 1).length);
  const schoolEqChildren = schoolEq.equity_intersection_children != null ? Number(schoolEq.equity_intersection_children) : null;
  const schoolTop20 = Number(schoolEq.top20_douars ?? located.filter((v) => v.school_eari_top20 === 1).length);

  const high = villages.filter((v) => v.geolocation_confidence === "high").length;
  const medium = villages.filter((v) => v.geolocation_confidence === "medium").length;

  const topCommunes = [...data.communes]
    .filter((c) => c.population_beyond_60_winter != null)
    .sort((a, b) => (b.population_beyond_60_winter ?? 0) - (a.population_beyond_60_winter ?? 0))
    .slice(0, 5);

  const healthBase = (h.r2_base_8m_60min ?? null) as Record<string, PlanSnap> | null;
  const healthPlans = healthBase
    ? PLAN_ORDER.map((o) => ({ key: o, ...healthBase[o], label: CONFIG.objectives[o].label })).filter((p) => p.people_reached != null)
    : [];
  const efficientSites = healthBase?.efficient?.selected_site_ids;
  const twinSites = !!efficientSites && efficientSites === healthBase?.balanced?.selected_site_ids;
  const schoolBase = (school.base_4m_30min ?? null) as Record<string, SchoolSnap> | null;

  const generated = dateLabel(data.manifest.generated_at);
  const sourceLabel = data.source === "api" ? "API PostGIS" : "Fichiers handoff";
  const healthCoverage = locatedPop ? Math.max(0, Math.min(100, 100 - (100 * beyond.winter) / locatedPop)) : null;

  return (
    <div className="dash-page">
      <main className="dash-wrap">
        <header className="dash-head">
          <div>
            <div className="dash-kicker">RifAccess · Région TTH</div>
            <h1>Dashboard</h1>
            <p>
              Vue d&apos;ensemble de l&apos;enclavement rural : {fmt(totalDouars)} douars, {fmt(data.communes.length)} communes rurales
              dans {fmt(data.provinces.length)} provinces, et ce que l&apos;éloignement coûte aux habitants pour atteindre les services essentiels.
            </p>
          </div>
          <div className="dash-head-side">
            <div className="dash-meta">
              <span className={`src-badge ${data.source}`}>{sourceLabel}</span>
              <span>Contrat v{data.manifest.schema_version}</span>
              {generated && <span>Données du {generated}</span>}
            </div>
            <div className="dash-actions">
              <Link className="dash-btn" href="/carte">Ouvrir la carte <span aria-hidden="true">→</span></Link>
              <Link className="dash-btn ghost" href="/douars">Voir les priorités</Link>
            </div>
          </div>
        </header>

        <section className="dash-kpis" aria-label="Indicateurs clés">
          <article className="dash-kpi">
            <span className="dash-kpi-l">Douars TTH</span>
            <b>{fmt(totalDouars)}</b>
            <small><strong>{fmt(locatedDouars)}</strong> localisés · <strong>{fmt(unlocatedDouars)}</strong> sans coordonnées</small>
          </article>
          <article className="dash-kpi">
            <span className="dash-kpi-l">Population rurale</span>
            <b>{fmt(totalPop)}</b>
            <small><strong>{fmt(locatedPop)}</strong> localisés · {fmt(unlocatedPop)} sans coordonnées</small>
          </article>
          <article className="dash-kpi hot">
            <span className="dash-kpi-l">À plus de {t} min</span>
            <b>{fmt(beyond.winter)}</b>
            <small>d&apos;un centre de santé en hiver · <strong>{fmt(pctLocated(beyond.winter), 1)} %</strong> des localisés</small>
          </article>
          <article className="dash-kpi warn">
            <span className="dash-kpi-l">Enfants à plus de {schoolThreshold} min</span>
            <b>{fmt(schoolBeyond)}</b>
            <small>d&apos;une école primaire · <strong>{fmt(schoolCoverage, 1)} %</strong> à moins de {schoolThreshold} min</small>
          </article>
          <article className="dash-kpi hot">
            <span className="dash-kpi-l">Double désavantage · santé</span>
            <b>{fmt(eqDouars)} <em>douars</em></b>
            <small><strong>{fmt(eqPop)}</strong> habitants cumulent forte vulnérabilité et fort isolement</small>
          </article>
          <article className="dash-kpi warn">
            <span className="dash-kpi-l">Double désavantage · école</span>
            <b>{fmt(schoolEqDouars)} <em>douars</em></b>
            <small><strong>{fmt(schoolEqChildren)}</strong> enfants cumulent vulnérabilité et éloignement de l&apos;école</small>
          </article>
        </section>

        <div className="dash-grid">
          <section className="dash-card dash-season" aria-labelledby="dash-season-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-season-h">Exposition saisonnière</h2>
                <p>Population au-delà de {t} min d&apos;un centre de santé</p>
              </div>
            </div>
            <div className="season-rows">
              {SEASONS.map((s) => {
                const n = beyond[s];
                const pct = pctLocated(n);
                return (
                  <div className="season-row" key={s}>
                    <span className="season-n">{SEASON_ICON[s]} {SEASON_NAME[s]}</span>
                    <div className="season-track" title={`${fmt(n)} habitants · ${fmt(pct, 1)} % des localisés`}>
                      <span style={{ width: `${Math.max(2, (100 * n) / maxBeyond)}%`, background: SEASON_COLOR[s] }} />
                    </div>
                    <b>{fmt(n)}</b>
                    <small>{fmt(pct, 1)} %</small>
                  </div>
                );
              })}
            </div>
            {hospital && (
              <div className="dash-sub">
                <span>Hôpital à plus de 120 min :</span>
                <span><b>{fmt(hospital.winter)}</b> en hiver</span>
                <span><b>{fmt(hospital.severe)}</b> en neige forte</span>
              </div>
            )}
            <Services vs={located} />
            <div className="dash-sub">
              <span>Fardeau d&apos;accès annuel :</span>
              {abi > 0 ? <span><b>{fmtHours(abi)}</b> de trajet cumulé (hypothèse)</span> : <span>non calculé</span>}
            </div>
            <div className="dash-read">
              <div className="dash-read-h">À retenir</div>
              <p>
                L&apos;enclavement est d&apos;abord hivernal : <b>×{fmt(beyond.winter / (beyond.summer || 1), 1)}</b> entre
                l&apos;été et l&apos;hiver, puis <b>×{fmt(beyond.severe / (beyond.winter || 1), 1)}</b> avec la neige forte.
              </p>
            </div>
            <p className="dash-note">
              Parts calculées sur les {fmt(locatedPop)} habitants localisés. Les {fmt(unlocatedDouars)} douars sans coordonnées
              ne peuvent pas être pris en compte dans les temps de trajet.
            </p>
          </section>

          <section className="dash-card dash-mapcard" aria-labelledby="dash-map-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-map-h">Où se trouve l&apos;enclavement</h2>
                <p>Indice EARI · {fmt(located.length)} douars localisés</p>
              </div>
              <Link href="/carte" className="dash-link">Carte interactive →</Link>
            </div>
            <MiniMap
              data={data}
              focus=""
              onPick={(code) => { selectCommune(code); router.push("/carte"); }}
              hint="Cliquez sur une commune pour l'ouvrir sur la carte"
              ariaLabel="Carte EARI des douars — cliquer sur une commune pour l'ouvrir sur la carte"
            />
            <div className="dash-map-legend">
              <span>EARI 0</span>
              <i className="dash-ramp" aria-hidden="true" />
              <span>100</span>
              <span className="dash-map-top"><i aria-hidden="true" />{fmt(top20)} douars dans le top 20 %</span>
            </div>
          </section>
        </div>

        <div className="dash-grid dash-grid-prio">
          <section className="dash-card" aria-labelledby="dash-prio-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-prio-h">Communes les plus touchées</h2>
                <p>Population au-delà de {t} min d&apos;un centre de santé, hiver</p>
              </div>
              <Link href="/douars" className="dash-link">Tous les douars →</Link>
            </div>
            <div className="dash-table-wrap" tabIndex={0} role="region" aria-label="Tableau des communes les plus touchées">
              <table className="dash-table" aria-label="Communes les plus touchées par l'enclavement hivernal">
                <thead>
                  <tr>
                    <th>Commune</th>
                    <th className="num">Hab. &gt; {t} min</th>
                    <th className="num">% &gt; {t} min</th>
                    <th className="num">EARI moy.</th>
                  </tr>
                </thead>
                <tbody>
                  {topCommunes.map((c) => (
                    <tr key={c.commune_code}>
                      <td><b>{c.commune_name_fr}</b><small>{c.province}</small></td>
                      <td className="num">{fmt(c.population_beyond_60_winter)}</td>
                      <td className="num">{fmt(c.pct_covered_60_winter == null ? null : 100 - c.pct_covered_60_winter, 1)} %</td>
                      <td className="num">{fmt(c.mean_eari, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="dash-note">
              Classement par population concernée, pas par taux : une grande commune peut avoir plus de monde au-delà du seuil
              qu&apos;une petite commune plus isolée.
            </p>
          </section>

          <section className="dash-card dash-health" aria-labelledby="dash-health-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-health-h">Accès aux soins</h2>
                <p>Centre de santé · seuil {t} min</p>
              </div>
              <Link href="/carte" className="dash-link" onClick={() => setState({ indicator: "health", season: "winter" })}>Explorer →</Link>
            </div>
            <div className="dash-big">
              <b>{fmt(beyond.winter)}</b>
              <span>personnes au-delà de {t} min en hiver</span>
            </div>
            <div className="dash-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(healthCoverage ?? 0)} aria-label="Part de la population localisée à moins de 60 min d'un centre de santé">
              <span style={{ width: `${healthCoverage ?? 0}%` }} />
            </div>
            <div className="dash-progress-l">
              <span>{fmt(healthCoverage, 1)} % à moins de {t} min</span>
              <span>{fmt(beyond.winter)} au-delà</span>
            </div>
            <div className="dash-mini-grid">
              <div><b>{fmt(eqDouars)}</b><span>douars en double désavantage</span></div>
              <div><b>{fmt(eqPop)}</b><span>habitants concernés</span></div>
              <div><b>{fmt(top20)}</b><span>douars dans le top 20 % EARI</span></div>
            </div>
            <p className="dash-note">En neige forte, {fmt(beyond.severe)} personnes restent au-delà de {t} min d&apos;un centre de santé.</p>
          </section>
        </div>

        <div className="dash-grid dash-grid-invest">
          <section className="dash-card dash-school" aria-labelledby="dash-school-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-school-h">Accès à l&apos;école</h2>
                <p>École primaire · seuil {schoolThreshold} min</p>
              </div>
              <Link
                href="/scenarios"
                className="dash-link"
                onClick={() => setState((s) => ({ scen: { ...s.scen, type: "school", ...CONFIG.scenarios.school.defaults, mode: "pre" } }))}
              >Scénarios →</Link>
            </div>
            <div className="dash-big amber">
              <b>{fmt(schoolBeyond)}</b>
              <span>enfants au-delà de {schoolThreshold} min en hiver</span>
            </div>
            <div className="dash-progress amber" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(Number(schoolCoverage ?? 0))} aria-label="Part des enfants à moins de 30 min d'une école primaire">
              <span style={{ width: `${schoolCoverage ?? 0}%` }} />
            </div>
            <div className="dash-progress-l">
              <span>{fmt(schoolCoverage, 1)} % à moins de {schoolThreshold} min</span>
              <span>{fmt(schoolBeyond)} au-delà</span>
            </div>
            <div className="dash-mini-grid">
              <div><b>{fmt(schoolEqDouars)}</b><span>douars en double désavantage</span></div>
              <div><b>{fmt(schoolEqChildren)}</b><span>enfants concernés</span></div>
              <div><b>{fmt(schoolTop20)}</b><span>douars top 20 % EARI école</span></div>
            </div>
            <p className="dash-note">Le seuil école est plus bas ({schoolThreshold} min) mais concerne les enfants de 7 à 12 ans.</p>
          </section>

          <section className="dash-card dash-invest" aria-labelledby="dash-invest-h">
            <div className="dash-card-h">
              <div>
                <h2 id="dash-invest-h">Trois options d&apos;investissement</h2>
                <p>{fmtMAD(CONFIG.scenarios.health.defaults.budget)} · seuil {t} min · centres de santé</p>
              </div>
              <Link
                href="/scenarios"
                className="dash-link"
                onClick={() => setState((s) => ({ scen: { ...s.scen, type: "health", ...CONFIG.scenarios.health.defaults, mode: "pre" } }))}
              >Comparer →</Link>
            </div>
            {healthPlans.length ? (
              <div className="dash-plans">
                {healthPlans.map((p) => (
                  <article className="dash-plan" key={p.key}>
                    <div className="dash-plan-h">
                      <b>{p.label}</b>
                      {p.key === "balanced" && twinSites ? (
                        <span className="dash-badge" title="À ce budget, ce plan choisit les mêmes sites que le plan efficace">mêmes sites</span>
                      ) : (
                        <span>{fmt(p.sites)} site{(p.sites ?? 0) > 1 ? "s" : ""}</span>
                      )}
                    </div>
                    <div className="dash-plan-n">+{fmt(p.people_reached)} <small>personnes</small></div>
                    <div className="dash-plan-m">
                      <b>+{fmt(p.coverage_gain_pp, 1)} pts</b> de couverture · dont {fmt(p.vulnerable_newly_covered)} en double désavantage
                    </div>
                  </article>
                ))}
              </div>
            ) : <p className="dash-note">Scénarios précalculés indisponibles.</p>}
            {schoolBase?.efficient?.children_reached != null && (
              <div className="dash-plan-school">
                <b>École</b>
                <span>
                  {fmtMAD(CONFIG.scenarios.school.defaults.budget)} / {schoolThreshold} min : +{fmt(schoolBase.efficient.children_reached)} enfants
                  avec le plan efficace, +{fmt(schoolBase.equity_first?.children_reached)} avec le plan équité.
                </span>
              </div>
            )}
            <p className="dash-note">
              Le choix entre couvrir le plus de monde et cibler les plus vulnérables revient au décideur. Les coûts sont des
              hypothèses de capital, hors fonctionnement.
            </p>
          </section>
        </div>

        <section className="dash-card dash-confidence" aria-labelledby="dash-conf-h">
          <div className="dash-card-h">
            <div>
              <h2 id="dash-conf-h">Qualité et couverture des données</h2>
              <p>{fmt(totalDouars)} douars · {fmt(data.communes.length)} communes rurales</p>
            </div>
            <Link href="/method" className="dash-link">Méthode &amp; limites →</Link>
          </div>
          <div
            className="conf-track"
            role="img"
            aria-label={`${fmt(high)} douars en confiance haute, ${fmt(medium)} en confiance moyenne, ${fmt(unlocatedDouars)} sans coordonnées`}
          >
            <span className="conf-high" style={{ flexGrow: high }} />
            <span className="conf-medium" style={{ flexGrow: medium }} />
            <span className="conf-unlocated" style={{ flexGrow: unlocatedDouars }} />
          </div>
          <div className="conf-legend">
            <span><i className="conf-high" />{fmt(high)} haute confiance</span>
            <span><i className="conf-medium" />{fmt(medium)} confiance moyenne</span>
            <span><i className="conf-unlocated" />{fmt(unlocatedDouars)} sans coordonnées</span>
          </div>
          <div className="dash-conf-grid">
            <div><b>{fmt(high)}</b><span>douars en confiance haute</span></div>
            <div><b>{fmt(medium)}</b><span>douars en confiance moyenne</span></div>
            <div className="red"><b>{fmt(unlocatedDouars)}</b><span>douars sans coordonnées</span></div>
            <div><b>{fmt(unlocatedPop)}</b><span>habitants non localisés ({fmt(unlocatedPct, 1)} %)</span></div>
          </div>
          <p className="dash-note">
            Les douars sans coordonnées ne sont ni cartographiés ni intégrés aux temps de trajet. RifAccess est validé sur
            données (desk), pas sur le terrain ; il aide à décider, il ne décide pas.
          </p>
        </section>

        <footer className="dash-footer">
          <span>Sources : HCP RGPH 2024 · MENPS · OpenStreetMap · Copernicus DEM · WorldPop · ERA5</span>
          <span>Contrat de données v{data.manifest.schema_version} · {sourceLabel}</span>
        </footer>
      </main>
    </div>
  );
}
