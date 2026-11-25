"use client";
// Méthode & limites: how the numbers are computed, and what they do not say (output/tables, desk validation).
import { useEffect, useState } from "react";
import { CONFIG } from "@/lib/config";
import { loadTables, type MethodTables } from "@/lib/data";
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

export default function MethodView() {
  const data = useUI((s) => s.data)!;
  const [T, setT] = useState<MethodTables | null>(null);
  useEffect(() => { loadTables().then(setT); }, []);
  if (!T) return <section className="brief method-only" id="method"><article className="paper doc"><p>Chargement…</p></article></section>;

  const hi = T.rai.find((r) => r.confidence === "high"), all = T.rai.find((r) => r.confidence === "all");
  const confN: Record<string, number> = { high: 0, medium: 0, low: 0 };
  data.villages.forEach((v) => { confN[v.geolocation_confidence]++; });
  const W = CONFIG.method.weights, TH = CONFIG.method.thresholds, t = CONFIG.thresholdMin;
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
                <div><span>Test classique : « un équipement existe dans le douar »</span><Bar width={hi.rai_classic_pct} label={pct(hi.rai_classic_pct)} color="#94a3b8" /></div>
                <div><span>À moins de {t} min d&apos;un centre de santé, en été</span><Bar width={hi.rai_time_summer_pct} label={pct(hi.rai_time_summer_pct)} color="#f0b429" /></div>
                <div><span>À moins de {t} min d&apos;un centre de santé, en hiver</span><Bar width={hi.rai_time_winter_pct} label={pct(hi.rai_time_winter_pct)} color="#c81e32" /></div>
              </div>
              <p><b>Écart d&apos;isolement = {fmt(hi.gap_winter_pp, 1)} points</b> (douars à géolocalisation haute confiance, {fmt(hi.population)} hab.). En incluant tous les douars, l&apos;écart monte à {fmt(all.gap_winter_pp, 1)} points, mais une partie vient des positions peu fiables : c&apos;est pourquoi le chiffre retenu est {fmt(hi.gap_winter_pp, 1)}.</p>
            </>
          ) : <p>Table de validation introuvable.</p>}
        </section>

        <section><h2>2. La chaîne de calcul</h2>
          <ol className="steps">
            <li><b>Données</b> : douars et population (HCP RGPH 2024), routes et équipements (OpenStreetMap, listes officielles), relief (Copernicus 30 m), population fine (WorldPop 2024), neige et pluie (ERA5).</li>
            <li><b>Géolocalisation</b> : le fichier HCP n&apos;a pas de coordonnées ; chaque douar est placé sur la carte avec une confiance haute ({confN.high}), moyenne ({confN.medium}) ou faible ({confN.low}).</li>
            <li><b>Temps de trajet</b> : marche jusqu&apos;à la route selon la pente (loi de Tobler), puis trajet en voiture sur le réseau routier. En hiver, la marche est 1,5 fois plus lente, davantage au-dessus de 1 200 m.</li>
            <li><b>Score d&apos;isolement (0–100)</b> : combine le temps vers chaque service par rapport à son seuil :
              <table className="bt mini"><thead><tr><th>Service</th><th className="num">Seuil</th><th className="num">Poids</th></tr></thead>
                <tbody>{Object.keys(W).map((k) => <tr key={k}><td>{CONFIG.method.labels[k] || k}</td><td className="num">{TH[k]} min</td><td className="num">{fmt(100 * W[k])} %</td></tr>)}</tbody>
              </table>
              Un douar est « isolé » s&apos;il est à plus de {t} min d&apos;un centre de santé en hiver.</li>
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
            <p className="bn">La direction des résultats tient si l&apos;on fait varier le seuil (±15 min), le budget et le coût (±20 %) et les poids de la demande. Les sites exacts, eux, changent avec le scénario : ce sont des options, pas une recommandation fixe.</p>
          </div>
        </section>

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

        <section className="cols small">
          <div><h2>Hypothèses</h2><ul>{ASSUMPTIONS.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h2>Limites</h2><ul>
            {CAVEATS.map((x) => <li key={x}>{x}</li>)}
            <li>Les données socio-économiques HCP manquent pour 20,7 % des douars.</li>
            <li>Les temps d&apos;été ne sont disponibles que pour le centre de santé dans le contrat actuel.</li>
          </ul></div>
        </section>

        {lic && (
          <section className="small"><h2>Licences et attributions (API)</h2>
            <ul>{Object.entries(lic).map(([k, v]) => <li key={k}><b>{k}</b> : {String(v)}</li>)}</ul>
          </section>
        )}
        <footer className="pf">
          Source des données de la page : {data.source === "api" ? "API RifAccess (backend de Taha) et " : ""}output/tables (validation sur données, {String(data.manifest.generated_at).slice(0, 10)}), output/handoff (contrat v{data.manifest.schema_version}), config/parameters.yml. Documents : docs/desk-validation.md, docs/final-report.md, models/m1_village_access/CARD.md.
        </footer>
      </article>
    </section>
  );
}
