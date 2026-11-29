"use client";
// Méthode & limites: how the numbers are computed, and what they do not say (output/tables, desk validation).
import { useEffect, useState } from "react";
import { CONFIG } from "@/lib/config";
import { loadTables, type MethodTables, type SensRow } from "@/lib/data";
import { fmt } from "@/lib/format";
import { useUI } from "@/lib/store";
import { ASSUMPTIONS, CAVEATS, FEAT_FR, GROUP_FR } from "@/lib/texts";

const pct = (x: unknown, d = 1) => `${fmt(x, d)} %`;

/** Horizontal bar: width in % of the track, with its own label. */
const Bar = ({ width, label, color, sm = false }: { width: number; label: string; color: string; sm?: boolean }) => (
  <div className={`mbar${sm ? " sm" : ""}`}>
    <i style={{ width: `${Math.max(0, Math.min(100, width))}%`, background: color }} />
    <b>{label}</b>
  </div>
);

function Importance({ T }: { T: MethodTables }) {
  if (!T.imp.length) return null;
  const grp: Record<string, string> = {};
  T.dict.forEach((d) => { grp[d.feature] = d.group; });
  const byG: Record<string, number> = {};
  T.imp.forEach((r) => { const g = GROUP_FR[grp[r.feature]] || "Autre"; byG[g] = (byG[g] || 0) + r.importance; });
  const groups = Object.entries(byG).sort((x, y) => y[1] - x[1]);
  const top = [...T.imp].sort((x, y) => y.importance - x.importance).slice(0, 8);
  const maxG = groups[0][1], maxF = top[0].importance;
  return (
    <section>
      <h2>3 bis. Ce qui explique le temps d&apos;accès</h2>
      <p>Pour chaque information donnée au modèle M1, de combien de minutes elle fait bouger la prédiction en moyenne (méthode SHAP, sur {fmt(T.imp.length)} variables).</p>
      <div className="cols">
        <div><h3 className="h3">Par famille</h3>
          <div className="gap">{groups.map(([g, v]) => <div key={g}><span>{g}</span><Bar width={(100 * v) / maxG} label={`${fmt(v, 1)} min`} color="#1e3a8a" sm /></div>)}</div>
        </div>
        <div><h3 className="h3">Les 8 variables les plus influentes</h3>
          <div className="gap">{top.map((r) => <div key={r.feature}><span>{FEAT_FR[r.feature] || r.feature}</span><Bar width={(100 * r.importance) / maxF} label={`${fmt(r.importance, 1)} min`} color="#2563eb" sm /></div>)}</div>
        </div>
      </div>
      <p className="bn"><b>À retenir :</b> être loin d&apos;une route ou d&apos;une piste pèse bien plus que l&apos;altitude ou la pente. Désenclaver passe d&apos;abord par le réseau routier. Attention : c&apos;est ce sur quoi le modèle s&apos;appuie, pas une preuve de cause à effet.</p>
    </section>
  );
}

/** EARI spike (docs/index-spike.md, decision D-026): what changes vs the old score. */
function EariSection({ T }: { T: MethodTables }) {
  const E = T.eari;
  if (!E) return null;
  const cmp = E.comparison || {}, sb = E.service_bundle || {}, se = E.seasonal || {};
  const groups = T.eariGroups;
  const label = (g: string) => g.includes("∩") ? "◆ Vulnérables ET très isolés (EARI)" : g.startsWith("EARI") ? "Top 20 % EARI (les plus isolés)" : "20 % les plus vulnérables (ancien groupe)";
  const atMost2 = ["0", "1", "2"].reduce((s, k) => s + (sb[k]?.population || 0), 0);
  // Baseline coverage read from the same table rows shown below, so the prose can never drift from the figures (index_equity_groups.csv).
  const ddGroup = groups.find((g) => String(g.group).includes("∩"));
  const vulGroup = groups.find((g) => !String(g.group).includes("∩") && !String(g.group).startsWith("EARI"));
  return (
    <section><h2>1 bis. Le nouvel indice de l&apos;équipe : EARI</h2>
      <p>L&apos;<b>EARI</b> (<i>Effective Access &amp; Resilience Index</i>, 0–100) reprend l&apos;ancien score (temps vers les 5 services comparé aux seuils) et ajoute :
        la <b>saison</b> (écart hiver − été vers le centre de santé) et la <b>capacité</b> (centre proche mais chargé, méthode E2SFCA).
        La vulnérabilité <b>amplifie</b> la note, sans la créer : un douar sans problème d&apos;accès reste à 0. C&apos;est l&apos;indice de priorité affiché ; l&apos;ancien score reste la référence (décision D-026).</p>
      <div className="cols">
        <div>
          <table className="bt"><thead><tr><th>Comparaison avec l&apos;ancien score</th><th className="num">Résultat</th></tr></thead><tbody>
            <tr><td>Corrélation des rangs (Spearman)</td><td className="num">{fmt(cmp.spearman, 3)}</td></tr>
            <tr><td>Douars communs dans le top 20 %</td><td className="num">{fmt(cmp.top20pct_overlap)} / {fmt(groups.find((g) => String(g.group).startsWith("EARI"))?.n ?? 159)}</td></tr>
            <tr><td>Douars communs dans le top 50</td><td className="num">{fmt(cmp.top50_overlap)} / 50</td></tr>
            <tr><td>Écart hiver − été médian (santé)</td><td className="num">{fmt(se.median_gap_min, 1)} min</td></tr>
            <tr><td>Douars avec plus de 30 min d&apos;écart</td><td className="num">{fmt(se.share_gt_30min_pct, 1)} %</td></tr>
          </tbody></table>
          <p className="bn">Le classement change peu : c&apos;est un affinement, pas une révolution. Il fait remonter quelques douars très touchés par l&apos;hiver.</p>
          {T.top20.length > 0 && (
            <table className="bt"><thead><tr><th>Douars qui changent</th><th>Commune</th><th className="num">Rang ancien → EARI</th><th className="num">Hiver − été</th></tr></thead><tbody>
              {T.top20.map((x) => {
                const up = String(x.direction).startsWith("Entered");
                return (
                  <tr key={String(x.douar_code)}>
                    <td className={up ? "over" : "dn"}>{up ? "↑ entre dans le top 20 %" : "↓ sort du top 20 %"}</td><td>{x.commune_fr}</td>
                    <td className="num">{fmt(x.rank_old)} → {fmt(x.rank_eari)}</td><td className="num">+{fmt(x.seasonal_gap_min)} min</td>
                  </tr>
                );
              })}
            </tbody></table>
          )}
        </div>
        <div>
          <table className="bt"><thead><tr><th>Services accessibles (hiver)</th><th className="num">Douars</th><th className="num">Habitants</th></tr></thead><tbody>
            {["0", "1", "2", "3", "4", "5"].map((k) => sb[k] && <tr key={k}><td>{k} / 5</td><td className="num">{fmt(sb[k].douars)}</td><td className="num">{fmt(sb[k].population)}</td></tr>)}
          </tbody></table>
          <p className="bn"><b>{fmt(atMost2)} habitants</b> n&apos;atteignent au plus que 2 des 5 services essentiels dans leur seuil.</p>
        </div>
      </div>
      {groups.length > 0 && (
        <>
          <table className="bt"><thead><tr><th>Groupe d&apos;équité</th><th className="num">Douars</th><th className="num">Habitants</th><th className="num">À moins de {CONFIG.thresholdMin} min (avant)</th><th className="num">EARI moyen</th></tr></thead><tbody>
            {groups.map((g) => (
              <tr key={String(g.group)} className={String(g.group).includes("∩") ? "hl" : ""}><td>{label(String(g.group))}</td><td className="num">{fmt(g.n)}</td><td className="num">{fmt(g.population)}</td><td className="num">{fmt(g.baseline_60min_pct, 1)} %</td><td className="num">{fmt(g.mean_eari, 1)}</td></tr>
            ))}
          </tbody></table>
          <p className="bn">L&apos;ancien groupe « vulnérables » était déjà couvert à {fmt(vulGroup?.baseline_60min_pct, 0)} %. Le groupe <b>◆ double désavantage</b> (vulnérables et très isolés) ne l&apos;est qu&apos;à {fmt(ddGroup?.baseline_60min_pct, 0)} % : c&apos;est désormais le groupe d&apos;équité des scénarios santé.</p>
        </>
      )}
    </section>
  );
}

const SENS_LABEL: Record<string, string> = {
  base: "Référence (8 M MAD, seuil 60 min, 4 M MAD par centre)",
  "budget_6.4M": "Budget −20 % (6,4 M MAD)", "budget_9.6M": "Budget +20 % (9,6 M MAD)",
  "cost_3.2M": "Coût par centre −20 % (3,2 M MAD)", "cost_4.8M": "Coût par centre +20 % (4,8 M MAD)",
  equal_douar_weights: "Tous les douars pèsent pareil", summer_season: "Saison : été",
  threshold_45: "Seuil 45 min", threshold_75: "Seuil 75 min", confidence_high: "Demande : douars bien localisés seulement",
  equity_eari_top20: "Groupe d'équité : top 20 % EARI", equity_vulnerability_q5: "Groupe d'équité : 20 % les plus vulnérables (ancien)",
  "vuln_weight_0.25": "Poids de la vulnérabilité 0,25", "vuln_weight_0.75": "Poids de la vulnérabilité 0,75",
};

/** output/tables/r2_sensitivity_summary.csv — people reached (and double disadvantage) per plan, one factor at a time. */
function Sensitivity({ rows }: { rows: SensRow[] }) {
  if (!rows.length) return null;
  const objs: Array<[string, string]> = [["efficient", "Efficace"], ["balanced", "Équilibré"], ["equity_first", "Équité d'abord"]];
  return (
    <section><h2>6 bis. Sensibilité des scénarios (santé)</h2>
      <table className="bt"><thead><tr><th>Si on change…</th>{objs.map(([k, l]) => <th key={k} className="num">{l}</th>)}</tr></thead><tbody>
        {rows.map((r) => (
          <tr key={r.scenario} className={r.scenario === "base" ? "hl" : ""}>
            <td>{SENS_LABEL[r.scenario] || r.scenario}</td>
            {objs.map(([k]) => <td key={k} className="num">+{fmt(r.reached[k])} <span className="muted">· ❤ {fmt(r.vul[k])}</span></td>)}
          </tr>
        ))}
      </tbody></table>
      <p className="bn">Personnes nouvellement à moins du seuil · ❤ = dont personnes du groupe d&apos;équité (double désavantage, sauf lignes « groupe d&apos;équité »). Le plan efficace atteint toujours le plus de monde, le plan équité d&apos;abord toujours le plus de personnes en double désavantage : le compromis entre les plans ne dépend pas de ces hypothèses.</p>
    </section>
  );
}

const MAPS: Array<[string, string]> = [
  ["index_eari.png", "Indice EARI"], ["index_difference.png", "EARI − ancien score"], ["index_equity_groups.png", "Groupes d'équité"],
  ["index_service_bundle.png", "Services accessibles sur 5"], ["r2_plans.png", "Plans d'investissement (R2)"], ["index_old.png", "Ancien score d'isolement"],
  ["school_siting.png", "Où construire des écoles (plan équilibré, 4 M MAD, 30 min)"],
  ["desk_validation.png", "Validation sur données : erreur du modèle, seuils, vulnérabilité"],
];

/** Team maps from output/maps (copied by scripts/sync-data.mjs). Click = full size. */
function Gallery() {
  const [open, setOpen] = useState<string | null>(null);
  const [missing, setMissing] = useState<Record<string, boolean>>({});
  const shown = MAPS.filter(([f]) => !missing[f]);
  if (!shown.length) return null;
  return (
    <section><h2>8. Cartes de l&apos;équipe</h2>
      <div className="gal">
        {shown.map(([f, label]) => (
          <button key={f} type="button" className="gal-item" onClick={() => setOpen(f)} title={`${label} — cliquer pour agrandir`}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={CONFIG.mapsBase + f} alt={label} onError={() => setMissing((m) => ({ ...m, [f]: true }))} />
            <span>{label}</span>
          </button>
        ))}
      </div>
      <p className="bn">Cartes produites par l&apos;équipe (dossier output/maps).</p>
      {open && (
        <div className="lightbox no-print" role="dialog" aria-label="Carte en grand" onClick={() => setOpen(null)}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={CONFIG.mapsBase + open} alt={MAPS.find(([f]) => f === open)?.[1] || ""} />
          <span>{MAPS.find(([f]) => f === open)?.[1]} · cliquer pour fermer</span>
        </div>
      )}
    </section>
  );
}

export default function MethodView() {
  const data = useUI((s) => s.data)!;
  const [T, setT] = useState<MethodTables | null>(null);
  useEffect(() => { loadTables().then(setT); }, []);
  if (!T) return <section className="brief method-only" id="method"><article className="paper doc"><p>Chargement…</p></article></section>;

  const hi = T.rai.find((r) => r.confidence === "high"), all = T.rai.find((r) => r.confidence === "all");
  const t = CONFIG.thresholdMin;
  // Share of the high-confidence population within the health threshold in winter (to contrast with the road-based RAI).
  const hv = data.villages.filter((v) => v.geolocation_confidence === "high");
  const hc = (100 * hv.filter((v) => (v.time_health_winter_min as number) <= t).reduce((a, v) => a + (v.population || 0), 0))
    / (hv.reduce((a, v) => a + (v.population || 0), 0) || 1);
  const confN: Record<string, number> = { high: 0, medium: 0, low: 0 };
  data.villages.forEach((v) => { confN[v.geolocation_confidence]++; });
  const W = CONFIG.method.weights, TH = CONFIG.method.thresholds;
  const base = T.cv.find((r) => r.model === "baseline_median"), full = T.cv.find((r) => r.model === "m1_full_spatial_cv");
  const rank = T.rank[0];
  const sev = data.severeSummary;
  const lic = data.methodology?.licensing_attributions as Record<string, string> | undefined;

  return (
    <section className="brief method-only" id="method">
      <article className="paper doc">
        <header className="ph1"><div>
          <div className="kicker">RifAccess · Méthode &amp; limites</div>
          <h1>Comment les chiffres sont calculés, et ce qu&apos;ils ne disent pas</h1>
          <div className="scope">Pilote : province de Chefchaouen · {fmt(data.villages.length)} douars · validé sur données, pas sur le terrain</div>
        </div></header>

        <section><h2>1. Le message central : la distance n&apos;est pas l&apos;accès</h2>
          {hi && all ? (
            <>
              <div className="gap">
                <div><span>Test classique (indice RAI) : « habite à moins de 2 km d&apos;une route »</span><Bar width={hi.rai_classic_pct} label={pct(hi.rai_classic_pct)} color="#94a3b8" /></div>
                <div><span>À moins de 30 min <b>de marche</b> d&apos;une route, en été</span><Bar width={hi.rai_time_summer_pct} label={pct(hi.rai_time_summer_pct)} color="#f0b429" /></div>
                <div><span>À moins de 30 min <b>de marche</b> d&apos;une route, en hiver</span><Bar width={hi.rai_time_winter_pct} label={pct(hi.rai_time_winter_pct)} color="#c81e32" /></div>
              </div>
              <p className="bn">Ces trois barres mesurent l&apos;accès à la <b>route</b> (indice RAI), pas au centre de santé : à moins de {t} min d&apos;un centre de santé en hiver, on compte {pct(hc)} de la population de ces douars.</p>
              <p><b>Écart d&apos;isolement = {fmt(hi.gap_winter_pp, 1)} points</b> (douars à géolocalisation haute confiance, {fmt(hi.population)} hab.). En incluant tous les douars, l&apos;écart monte à {fmt(all.gap_winter_pp, 1)} points, mais une partie vient des positions peu fiables : c&apos;est pourquoi le chiffre retenu est {fmt(hi.gap_winter_pp, 1)}.</p>
            </>
          ) : <p>Table de validation introuvable.</p>}
        </section>

        <EariSection T={T} />

        <section><h2>2. La chaîne de calcul</h2>
          <ol className="steps">
            <li><b>Données</b> : douars et population (HCP RGPH 2024), routes et équipements (OpenStreetMap, listes officielles), relief (Copernicus 30 m), population fine (WorldPop 2024), neige et pluie (ERA5).</li>
            <li><b>Géolocalisation</b> : le fichier HCP n&apos;a pas de coordonnées ; chaque douar est placé sur la carte avec une confiance haute ({confN.high}), moyenne ({confN.medium}) ou faible ({confN.low}).</li>
            <li><b>Temps de trajet</b> : marche jusqu&apos;à la route selon la pente (loi de Tobler), puis trajet en voiture sur le réseau routier. En hiver, la marche est 1,5 fois plus lente, davantage au-dessus de 1 200 m.</li>
            <li><b>Score d&apos;isolement (0–100)</b> : combine le temps vers chaque service par rapport à son seuil :
              <table className="bt mini"><thead><tr><th>Service</th><th className="num">Seuil</th><th className="num">Poids</th></tr></thead>
                <tbody>{Object.keys(W).map((k) => <tr key={k}><td>{CONFIG.method.labels[k] || k}</td><td className="num">{TH[k]} min</td><td className="num">{fmt(100 * W[k])} %</td></tr>)}</tbody>
              </table>
              Un douar est « isolé » s&apos;il est à plus de {t} min d&apos;un centre de santé en hiver. L&apos;équipe a ensuite adopté l&apos;<b>EARI</b> (section 1 bis) comme indice de priorité.</li>
            <li><b>Modèle M1</b> : un modèle d&apos;apprentissage (LightGBM) estime le temps hivernal là où le calcul SIG est fragile et donne une fourchette à 80 %.</li>
            <li><b>Scénarios</b> : {fmt(523)} sites candidats (pente ≤ 15 %, route à moins de 2 km, au moins 1 000 habitants à 5 km), puis une optimisation choisit les sites qui couvrent le plus de population sous le seuil, avec trois objectifs : efficace, équilibré, équité d&apos;abord.</li>
          </ol>
        </section>

        <section><h2>3. Qualité du modèle M1</h2>
          <p>Validation croisée par commune (le modèle n&apos;a jamais vu la commune qu&apos;il prédit). Erreur moyenne : <b>{full ? fmt(full.mae, 1) : "–"} min</b>, contre {base ? fmt(base.mae, 1) : "–"} min pour une estimation naïve.</p>
          {T.m1.length > 0 && (
            <table className="bt"><thead><tr><th>Douars</th><th className="num">Nombre</th><th className="num">Erreur moyenne</th><th className="num">R²</th><th className="num">Intervalle 80 % respecté</th></tr></thead>
              <tbody>{T.m1.map((r) => (
                <tr key={r.confidence}>
                  <td>{r.confidence === "all" ? "Tous" : "Confiance " + CONFIG.confidenceLabels[r.confidence].toLowerCase()}</td>
                  <td className="num">{fmt(r.n)}</td><td className={`num${r.confidence === "low" ? " over" : ""}`}>{fmt(r.mae, 1)} min</td>
                  <td className="num">{fmt(r.r2, 2)}</td><td className="num">{pct(100 * r.coverage_80, 0)}</td>
                </tr>
              ))}</tbody>
            </table>
          )}
          <p className="bn">Sur les douars à position peu fiable, l&apos;erreur est 1,6 fois plus grande : ils servent au diagnostic, pas à la décision. M1 sous-estime les douars les plus isolés (plus de 200 min) : pour eux, on garde le temps SIG.</p>
        </section>

        <Importance T={T} />

        <section className="cols">
          <div><h2>4. Sensibilité au seuil</h2>
            {T.thr.length > 0 && (
              <table className="bt"><thead><tr><th>Seuil santé</th><th className="num">Habitants au-delà</th><th className="num">Part de la population</th></tr></thead>
                <tbody>{T.thr.map((r) => (
                  <tr key={r.health_threshold_min} className={r.health_threshold_min === t ? "hl" : ""}><td>{r.health_threshold_min} min</td><td className="num">{fmt(r.pop_over_threshold)}</td><td className="num">{pct(r.pct_over_threshold)}</td></tr>
                ))}</tbody>
              </table>
            )}
            {sev && (
              <>
                <h2>… et à la saison</h2>
                <table className="bt"><thead><tr><th>Saison</th><th className="num">Habitants à plus de {t} min</th></tr></thead>
                  <tbody>
                    <tr><td>Été</td><td className="num">{fmt(sev.pop_beyond_60.summer)}</td></tr>
                    <tr className="hl"><td>Hiver modéré (référence)</td><td className="num">{fmt(sev.pop_beyond_60.winter)}</td></tr>
                    <tr><td>Neige forte</td><td className="num">{fmt(sev.pop_beyond_60.severe)}</td></tr>
                  </tbody>
                </table>
              </>
            )}
            <p className="bn">Le seuil de {t} min est un choix politique, pas un fait naturel.</p>
          </div>
          <div><h2>5. Stabilité du classement</h2>
            {rank && <p>Entre le classement de tous les douars et celui des seuls douars bien localisés, seuls <b>{rank.top20_overlap_isolation} des 20</b> premiers sont communs ({rank.top50_overlap_isolation} sur 50).</p>}
            <p className="bn">Une liste publique des « 20 douars les plus isolés » serait trompeuse sans filtre de confiance : c&apos;est pour cela que le tableau des douars propose ce filtre.</p>
            <h2>6. Scénarios</h2>
            <p className="bn">La direction des résultats tient quand on fait varier le seuil, le budget, le coût et les poids de la demande (tableau 6 bis). Les sites exacts, eux, changent avec le scénario : ce sont des options, pas une recommandation fixe.</p>
          </div>
        </section>

        <Sensitivity rows={T.sens} />

        <section><h2>7. Équité</h2>
          {T.eq.length > 0 && (
            <table className="bt"><thead><tr><th>Groupe de vulnérabilité</th><th className="num">Habitants</th><th className="num">Temps moyen hiver</th><th className="num">À moins de {t} min</th></tr></thead>
              <tbody>{T.eq.map((r) => (
                <tr key={String(r.quintile)}><td>{String(r.quintile).replace("lowest", "(le moins)").replace("highest", "(le plus)")}</td><td className="num">{fmt(r.population)}</td><td className="num">{fmt(r.mean_health_winter_min)} min</td><td className="num">{pct(r.coverage_60min_pct, 0)}</td></tr>
              ))}</tbody>
            </table>
          )}
          <p className="bn">Le groupe du milieu (Q3) a le plus mauvais accès : cela reflète surtout de petits douars dispersés. L&apos;indicateur de vulnérabilité est un ratio de dépendance (jeunes et âgés), pas une mesure de pauvreté : c&apos;est un signal, pas une conclusion.</p>
        </section>

        <Gallery />

        <section className="cols small">
          <div><h2>Hypothèses</h2><ul>{ASSUMPTIONS.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h2>Limites</h2><ul>
            {CAVEATS.map((x) => <li key={x}>{x}</li>)}
            <li>Les données socio-économiques HCP manquent pour 20,7 % des douars.</li>
            <li>Les temps d&apos;été ne sont disponibles que pour le centre de santé dans le contrat actuel.</li>
            <li>EARI : la capacité est un percentile relatif (E2SFCA, poids par type d&apos;établissement), la saison ne regarde que la santé.</li>
            <li>Contraintes des sites : aires protégées (OSM) et crue de 100 ans (JRC) exclues d&apos;office (43 sites sur 523) ; forêt, rivière à moins de 100 m et crue de 500 ans restent des signaux à vérifier.</li>
          </ul></div>
        </section>

        {lic && (
          <section className="small"><h2>Licences et attributions (API)</h2>
            <ul>{Object.entries(lic).map(([k, v]) => <li key={k}><b>{k}</b> : {String(v)}</li>)}</ul>
          </section>
        )}
        <footer className="pf">
          Source des données de la page : {data.source === "api" ? "API RifAccess et " : ""}output/tables (validation sur données, {String(data.manifest.generated_at).slice(0, 10)}), output/handoff (contrat v{data.manifest.schema_version}), config/parameters.yml. Documents : docs/desk-validation.md, docs/final-report.md, models/m1_village_access/CARD.md.
        </footer>
      </article>
    </section>
  );
}
