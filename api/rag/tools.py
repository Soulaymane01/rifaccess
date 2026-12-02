"""Parameterized data tools for the RifAccess RAG backend.

Every number returned to the user comes from one of these functions. The LLM
never sees a live database cursor and never writes SQL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from api.rag import db, knowledge
from api.rag.config import (
    DATA_POLICY,
    PLAN_BUDGETS,
    PLAN_THRESHOLDS,
    SCENARIO_CONFIG,
    SERVICE_LABELS,
    SERVICE_THRESHOLDS,
    SERVICE_TIME_COLUMNS,
)
from api.rag.entities import Entity, normalize
from api.rag.intent import Intent

_ALLOWED_COMMUNE_ORDER_COLS = frozenset({"r1_priority_rank", "mean_eari"})
_ALLOWED_VILLAGE_RANK_COLS = frozenset({
    "eari",
    "isolation_score_winter",
    "time_health_winter_min",
    "time_primary_school_winter_min",
    "time_hospital_winter_min",
    "time_road_winter_min",
})
_ALLOWED_TIME_COLS = frozenset(SERVICE_TIME_COLUMNS.values())
_ALLOWED_PLAN_TABLES = frozenset({"r2_plans", "school_plans"})
_ALLOWED_SITE_TABLES = frozenset({"r2_sites", "school_sites"})


def _require_identifier(name: str, allowed: frozenset[str], label: str) -> str:
    if name not in allowed:
        raise ValueError(f"Invalid {label}: {name!r}")
    return name


@dataclass
class ToolResult:
    answer: str
    facts: dict[str, Any] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    map_focus: dict[str, Any] | None = None
    mode: str = "deterministic"


def _fmt(value: Any, digits: int = 0) -> str:
    if value is None:
        return "non disponible"
    try:
        number = float(value)
        if digits == 0:
            return f"{number:,.0f}".replace(",", " ")
        return f"{number:,.{digits}f}".replace(",", " ").replace(".", ",")
    except Exception:  # noqa: BLE001
        return str(value)


def _pct(value: Any, digits: int = 1) -> str:
    return f"{_fmt(value, digits)} %"


def _min(value: Any, digits: int = 1) -> str:
    return f"{_fmt(value, digits)} min"


def _mad(value: Any) -> str:
    return f"{_fmt(value, 0)} MAD"


def _conf(value: str | None) -> str:
    if value is None or not str(value).strip():
        return "inconnue"
    mapping = {"high": "haute", "medium": "moyenne", "unlocated": "non localisée"}
    key = str(value).strip().lower()
    if key in mapping:
        return mapping[key]
    return f"inconnue ({value})"


def _points_map(points: list[dict[str, Any]], action: str = "highlight_and_fly") -> dict[str, Any] | None:
    located = [p for p in points if p.get("lat") is not None and p.get("lon") is not None]
    codes = [str(p["douar_code"]) for p in located if p.get("douar_code")]
    communes = sorted({str(p["commune_code"]) for p in located if p.get("commune_code")})
    if not located:
        return None
    lons = [float(p["lon"]) for p in located]
    lats = [float(p["lat"]) for p in located]
    pad = 0.03
    return {
        "action": action,
        "douar_codes": codes,
        "commune_codes": communes,
        "facility_ids": [str(p["facility_id"]) for p in located if p.get("facility_id")],
        "site_ids": [str(p["site_id"]) for p in located if p.get("site_id")],
        "bbox": [min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad],
    }


def profile(entity: Entity, intent: Intent) -> ToolResult:
    if entity.kind == "province":
        return province_profile(entity, intent)
    if entity.kind == "commune":
        return commune_profile(entity, intent)
    if entity.kind == "facility":
        return facility_profile(entity, intent)
    return village_profile(entity, intent)


def province_profile(entity: Entity, intent: Intent) -> ToolResult:
    prov = entity.name
    v_row = db.fetch_one(
        """
        select count(*) as douars,
               count(*) filter (where lat is not null) as located,
               count(*) filter (where lat is null) as unlocated,
               coalesce(sum(population), 0) as population,
               coalesce(sum(population) filter (where lat is not null), 0) as located_population,
               coalesce(sum(population) filter (where lat is null), 0) as unlocated_population,
               coalesce(sum(population) filter (where time_health_winter_min <= 60), 0) as covered_60,
               coalesce(sum(population) filter (where time_health_winter_min > 60), 0) as beyond_60
        from r1_villages where province = :province
        """,
        {"province": prov},
    ) or {}
    c_row = db.fetch_one(
        """
        select count(*) as rural_communes,
               avg(mean_eari) as mean_eari
        from r1_communes where province = :province
        """,
        {"province": prov},
    ) or {}
    all_c = db.fetch_one(
        "select count(*) as total_communes from tth_communes where province = :province",
        {"province": prov},
    ) or {}
    top = db.fetch_all(
        """
        select douar_code, douar_name_ar, commune_code, commune_name_fr, population,
               eari, time_health_winter_min, geolocation_confidence, lat, lon
        from r1_villages
        where province = :province and eari is not null
        order by eari desc limit 5
        """,
        {"province": prov},
    )
    located_pop = float(v_row.get("covered_60") or 0) + float(v_row.get("beyond_60") or 0)
    cov_pct = (100 * float(v_row.get("covered_60") or 0) / located_pop) if located_pop else None
    manifest = knowledge.PROVINCE_MANIFESTS.get(prov, {})
    headline = manifest.get("headline", {}) if isinstance(manifest, dict) else {}
    eari_mean = (headline.get("r1_eari") or {}).get("mean") if isinstance(headline.get("r1_eari"), dict) else None
    if eari_mean is None:
        eari_mean = c_row.get("mean_eari")
    top_text = "\n".join(
        f"  {i}. {r.get('douar_name_ar') or r['douar_code']} ({r.get('commune_name_fr')}) — "
        f"EARI {_fmt(r.get('eari'), 1)}, {_min(r.get('time_health_winter_min'))}, {_fmt(r.get('population'))} hab."
        for i, r in enumerate(top, 1)
    )
    caveat = ""
    if prov == "Ouezzane":
        caveat = "\n\n_Attention_ : seulement 20/509 douars (3,9 %) sont localisés à Ouezzane ; EARI et R2 ne portent que sur ces 20 douars."
    elif prov == "M'diq-Fnideq":
        caveat = "\n\n_Attention_ : échantillon réduit (16 douars localisés, 4/13 centres localisés ; AUC M2 santé 0,375)."
    elif prov == "Al Hoceima":
        caveat = "\n\n_Note HCP_ : attributs démographiques disponibles pour 355/429 douars localisés (non imputés ailleurs)."

    answer = (
        f"**Province de {prov}**"
        + (" (pilote historique Stage 05)" if prov == "Chefchaouen" else " (région TTH)")
        + " :\n\n"
        f"- Population rurale : **{_fmt(v_row.get('population'))} hab.** ; "
        f"**{_fmt(v_row.get('douars'))} douars** ({_fmt(v_row.get('located'))} localisés, "
        f"{_fmt(v_row.get('unlocated'))} non localisés = {_fmt(v_row.get('unlocated_population'))} hab.).\n"
        f"- Communes : **{_fmt(c_row.get('rural_communes'))} rurales (R1)** sur {_fmt(all_c.get('total_communes'))} au total.\n"
        f"- Couverture santé 60 min (localisés) : **{_pct(cov_pct)}** ; "
        f"**{_fmt(v_row.get('beyond_60'))} personnes** au-delà.\n"
        f"- EARI moyen : **{_fmt(eari_mean, 1)}/100**.\n"
        f"- Top douars EARI :\n{top_text or '  —'}"
        + caveat
    )
    return ToolResult(
        answer=answer,
        facts={
            "province": prov,
            **v_row,
            **c_row,
            **all_c,
            "coverage_60_pct": cov_pct,
            "eari_mean": eari_mean,
            "top_douars": top,
        },
        sources=[
            {"type": "postgis", "name": "r1_villages", "filter": f"province={prov}"},
            {"type": "postgis", "name": "r1_communes", "filter": f"province={prov}"},
        ],
        tool_calls=["province_profile"],
        map_focus=_points_map(top),
    )


def village_profile(entity: Entity, intent: Intent) -> ToolResult:
    row = db.fetch_one(
        """
        select douar_code, douar_name_ar, commune_code, commune_name_fr, province,
               lat, lon, geolocation_confidence, population, households,
               vulnerability_pct, time_health_winter_min, time_health_summer_min,
               time_primary_school_winter_min, time_college_winter_min,
               time_hospital_winter_min, time_road_winter_min,
               isolation_score_winter, isolated_flag_winter, reasons_winter,
               eari, eari_rank, regional_eari_rank, eari_top20, equity_intersection, service_bundle,
               abi_total, abi_per_capita, school_eari, school_eari_rank,
               m1_pred_winter_min, m1_p10_winter_min, m1_q90_winter_min,
               m1_interval_width_min, nearest_primary_school_name
        from r1_villages where douar_code = :code
        """,
        {"code": entity.code},
    )
    if not row:
        geo = db.fetch_one(
            """
            select douar_code, douar_ar, commune_fr, province_fr, confidence, lat, lon, population
            from douars_geolocated where douar_code = :code
            """,
            {"code": entity.code},
        )
        if not geo:
            return ToolResult(
                answer=f"Je ne trouve pas le douar `{entity.code}` dans la base.",
                sources=[{"type": "postgis", "name": "r1_villages"}],
                tool_calls=["village_profile"],
            )
        m1_tth = None
        try:
            m1_tth = db.fetch_one(
                "select m1_pred_cv, m1_q10_cv, m1_q90_cv from r1_m1_tth where douar_code = :code",
                {"code": entity.code},
            )
        except Exception:  # noqa: BLE001
            m1_tth = None

        sources = [{"type": "postgis", "name": "douars_geolocated", "filter": f"douar_code={entity.code}"}]
        facts_out: dict[str, Any] = {"douar_code": entity.code, "outside_pilot": True}
        m1_line = ""
        if m1_tth and m1_tth.get("m1_pred_cv") is not None and geo.get("confidence") != "unlocated":
            m1_line = (
                f"\n- **M1 régional** (substitut hors pilote, R² faible) : **{_min(m1_tth['m1_pred_cv'])}** "
                f"[{_min(m1_tth.get('m1_q10_cv'))} – {_min(m1_tth.get('m1_q90_cv'))}]"
            )
            sources.append({"type": "postgis", "name": "r1_m1_tth", "filter": f"douar_code={entity.code}"})
            facts_out["m1_pred_cv"] = m1_tth["m1_pred_cv"]
            facts_out["m1_q10_cv"] = m1_tth.get("m1_q10_cv")
            facts_out["m1_q90_cv"] = m1_tth.get("m1_q90_cv")

        answer = (
            f"**{geo.get('douar_ar') or entity.code}** — {geo.get('commune_fr')}, "
            f"{geo.get('province_fr')}. Population {_fmt(geo.get('population'))}. "
            f"Ce douar est **{_conf(geo.get('confidence'))}** et hors du pilote Stage 05 : "
            "aucun temps d'accès réseau n'est disponible. Utiliser l'estimation régionale M1 "
            "avec prudence (R² faible hors pilote)."
            + m1_line
        )
        return ToolResult(
            answer=answer,
            facts=facts_out,
            sources=sources,
            tool_calls=["village_profile"],
            map_focus=_points_map([geo]),
        )

    if row.get("geolocation_confidence") == "unlocated" or row.get("lat") is None:
        return ToolResult(
            answer=(
                f"**{row.get('douar_name_ar') or row['douar_code']}** — {row.get('commune_name_fr')}, "
                f"{row.get('province')}. Population **{_fmt(row.get('population'))}**.\n\n"
                "Ce douar est **non localisé** : il n'a ni coordonnées fiables ni temps Stage 05. "
                "Aucun temps de trajet n'est calculé ; il ne doit pas être traité comme 0 min "
                "ni recevoir une coordonnée inventée. Il reste dans les totaux de population, "
                "mais il est exclu des agrégats de temps. Utiliser l'estimation régionale M1 "
                "avec prudence si elle existe.\n\n"
                f"Raison : `{row.get('reasons_winter') or 'unlocated_no_coordinates'}`."
            ),
            facts={
                "douar_code": row["douar_code"],
                "population": row.get("population"),
                "confidence": row.get("geolocation_confidence"),
                "unlocated": True,
                "health_winter_min": None,
            },
            sources=[{"type": "postgis", "name": "r1_villages", "filter": f"douar_code={row['douar_code']}"}],
            tool_calls=["village_profile"],
            map_focus=None,
        )

    health = row.get("time_health_winter_min")
    covered = health is not None and float(health) <= 60
    status = "dans le seuil de 60 min" if covered else "au-delà de 60 min"
    if health is None:
        status = "non calculé (douar non localisé)"
    answer = (
        f"**{row.get('douar_name_ar') or row['douar_code']}** — {row.get('commune_name_fr')}, "
        f"{row.get('province')}. Population **{_fmt(row.get('population'))}**, "
        f"confiance **{_conf(row.get('geolocation_confidence'))}**.\n\n"
        f"- **EARI : {_fmt(row.get('eari'), 1)}/100** (rang province {_fmt(row.get('eari_rank'))}"
        + (
            f", rang TTH {_fmt(row.get('regional_eari_rank'))}"
            if row.get("regional_eari_rank") is not None
            else ""
        )
        + f" ; top 20 % : {'oui' if row.get('eari_top20') else 'non'})\n"
        f"- Panier de services : **{_fmt(row.get('service_bundle'))}/5**\n"
        f"- Centre de santé hiver : **{_min(health)}** — {status}"
        f"{' ; été ' + _min(row.get('time_health_summer_min')) if row.get('time_health_summer_min') is not None else ''}\n"
        f"- École primaire : {_min(row.get('time_primary_school_winter_min'))} · "
        f"collège : {_min(row.get('time_college_winter_min'))} · "
        f"hôpital : {_min(row.get('time_hospital_winter_min'))}\n"
        f"- Vulnérabilité : {_pct(100 * float(row['vulnerability_pct'])) if row.get('vulnerability_pct') is not None else 'non disponible'} ; "
        f"ABI : {_fmt(row.get('abi_total'))} heures-personnes/an\n"
        f"- M1 : {_min(row.get('m1_pred_winter_min'))} "
        f"[{_min(row.get('m1_p10_winter_min'))} – {_min(row.get('m1_q90_winter_min'))}]"
        f"{' ; source Stage 05 / M1 TTH' if row.get('m1_pred_winter_min') is not None else ''}\n"
        f"- Raisons : `{row.get('reasons_winter') or '—'}`"
    )
    return ToolResult(
        answer=answer,
        facts={
            "douar_code": row["douar_code"],
            "province": row.get("province"),
            "population": row.get("population"),
            "eari": row.get("eari"),
            "regional_eari_rank": row.get("regional_eari_rank"),
            "service_bundle": row.get("service_bundle"),
            "health_winter_min": health,
            "confidence": row.get("geolocation_confidence"),
            "covered_60": covered,
        },
        sources=[{"type": "postgis", "name": "r1_villages", "filter": f"douar_code={row['douar_code']}"}],
        tool_calls=["village_profile"],
        map_focus=_points_map([row]),
    )


def commune_profile(entity: Entity, intent: Intent) -> ToolResult:
    row = db.fetch_one(
        """
        select commune_code, commune_name_fr, province, douars, douars_located, douars_unlocated,
               population, population_located, population_unlocated,
               pct_covered_60_winter, population_beyond_60_winter,
               mean_time_health_winter_min, mean_eari, equity_intersection_douars,
               equity_intersection_population, mean_school_eari,
               school_equity_intersection_douars, r1_priority_rank, regional_priority_rank
        from r1_communes where commune_code = :code
        """,
        {"code": entity.code},
    )
    if not row:
        outside = db.fetch_one(
            "select commune_code, commune_name_fr, province, commune_type from tth_communes where commune_code = :code",
            {"code": entity.code},
        )
        if outside:
            scope_info = knowledge.get_scope()
            province = outside.get("province")
            name = outside.get("commune_name_fr") or entity.name
            ctype = outside.get("commune_type") or "urbaine"
            suffix = f" ({province})" if province and province != name else ""
            return ToolResult(
                answer=(
                    f"**{name}**{suffix} est une commune **{ctype}** ({outside.get('commune_type') or 'urban'}) : "
                    f"les indicateurs R1/EARI portent sur les **{scope_info['tth_rural_communes']} communes rurales** "
                    f"de la région TTH ({scope_info['tth_communes']} communes au total)."
                ),
                facts={"commune_code": entity.code, "outside_rural_r1": True, "commune_type": ctype},
                sources=[{"type": "postgis", "name": "tth_communes", "filter": f"commune_code={entity.code}"}],
                tool_calls=["urban_commune_guard"],
            )
        return ToolResult(
            answer=f"Je ne trouve pas la commune `{entity.code}` dans la base.",
            tool_calls=["commune_profile"],
        )
    top = db.fetch_all(
        """
        select douar_code, douar_name_ar, commune_code, population, eari,
               time_health_winter_min, geolocation_confidence, lat, lon
        from r1_villages where commune_code = :code and eari is not null
        order by eari desc limit 5
        """,
        {"code": entity.code},
    )
    top_text = "\n".join(
        f"  {i}. {r.get('douar_name_ar') or r['douar_code']} — EARI {_fmt(r.get('eari'), 1)}, "
        f"{_min(r.get('time_health_winter_min'))}, {_fmt(r.get('population'))} hab."
        for i, r in enumerate(top, 1)
    )
    scope_info = knowledge.get_scope()
    prov = row.get("province") or entity.province or "TTH"
    prov_count_row = db.fetch_one(
        "select count(*) as n from r1_communes where province = :province",
        {"province": prov},
    ) or {}
    prov_n = prov_count_row.get("n") or scope_info["communes"]
    reg_rank_str = (
        f" ; rang TTH **{_fmt(row.get('regional_priority_rank'))}/{scope_info['tth_rural_communes']}**"
        if row.get("regional_priority_rank") is not None
        else ""
    )
    answer = (
        f"**{row['commune_name_fr']}** ({prov}) — priorité R1 province **{_fmt(row.get('r1_priority_rank'))}/{prov_n}**"
        f"{reg_rank_str}.\n\n"
        f"- Population : **{_fmt(row.get('population'))}** ; "
        f"{_fmt(row.get('douars'))} douars, dont {_fmt(row.get('douars_located'))} localisés "
        f"et {_fmt(row.get('douars_unlocated'))} non localisés.\n"
        f"- Couverture 60 min hiver : **{_pct(row.get('pct_covered_60_winter'))}** ; "
        f"**{_fmt(row.get('population_beyond_60_winter'))}** personnes au-delà.\n"
        f"- Temps moyen santé : {_min(row.get('mean_time_health_winter_min'))} ; "
        f"EARI moyen : {_fmt(row.get('mean_eari'), 1)}.\n"
        f"- Groupe d'équité (vulnérabilité ∩ EARI) : **{_fmt(row.get('equity_intersection_douars'))} douars, "
        f"{_fmt(row.get('equity_intersection_population'))} personnes**.\n"
        f"- Top douars EARI :\n{top_text or '  —'}"
    )
    return ToolResult(
        answer=answer,
        facts={**row, "top_douars": top},
        sources=[{"type": "postgis", "name": "r1_communes", "filter": f"commune_code={row['commune_code']}"}],
        tool_calls=["commune_profile"],
        map_focus=_points_map(top),
    )


def facility_profile(entity: Entity, intent: Intent) -> ToolResult:
    row = db.fetch_one(
        "select facility_id, name, type, commune_code, province, source from facilities_tth where facility_id = :code",
        {"code": entity.code},
    )
    if not row:
        return ToolResult(answer=f"Je ne trouve pas l'établissement `{entity.code}`.", tool_calls=["facility_profile"])
    return ToolResult(
        answer=(
            f"**{row['name']}** — type `{row['type']}`, commune `{row.get('commune_code')}`, "
            f"{row.get('province')}. Source : {row.get('source')}."
        ),
        facts=row,
        sources=[{"type": "postgis", "name": "facilities_tth", "filter": f"facility_id={row['facility_id']}"}],
        tool_calls=["facility_profile"],
    )


def _row_value(row: dict[str, Any] | None, key: str, formatter) -> str:
    if not row or row.get(key) is None:
        return "—"
    return formatter(row.get(key))


def _province_compare_row(province: str) -> dict[str, Any]:
    v = db.fetch_one(
        """
        select count(*) as douars,
               count(*) filter (where lat is not null) as located,
               count(*) filter (where lat is null) as unlocated,
               sum(population) as population,
               sum(population) filter (where time_health_winter_min <= 60) as covered_60,
               sum(population) filter (where time_health_winter_min > 60) as beyond_60
        from r1_villages where province = :province
        """,
        {"province": province},
    ) or {}
    c = db.fetch_one(
        "select count(*) as rural_communes, avg(mean_eari) as mean_eari from r1_communes where province = :province",
        {"province": province},
    ) or {}
    loc_pop = float(v.get("covered_60") or 0) + float(v.get("beyond_60") or 0)
    cov_pct = (100 * float(v.get("covered_60") or 0) / loc_pop) if loc_pop else None
    manifest = knowledge.PROVINCE_MANIFESTS.get(province, {})
    eari_h = (manifest.get("headline") or {}).get("r1_eari") if isinstance(manifest, dict) else None
    mean_eari = eari_h.get("mean") if isinstance(eari_h, dict) else c.get("mean_eari")
    return {
        "province": province,
        **v,
        "rural_communes": c.get("rural_communes"),
        "pct_covered_60_winter": cov_pct,
        "mean_eari": mean_eari,
    }


def compare(intent: Intent) -> ToolResult:
    entities = intent.entities[:2]
    if len(entities) < 2:
        return ToolResult(
            answer="Donnez deux douars, deux communes ou deux provinces à comparer.",
            tool_calls=["compare_entities"],
        )
    if entities[0].kind != entities[1].kind:
        return ToolResult(
            answer="Je peux comparer deux douars entre eux, deux communes entre elles ou deux provinces entre elles.",
            tool_calls=["compare_entities"],
        )

    kind = entities[0].kind
    if kind == "province":
        rows = [_province_compare_row(e.name) for e in entities]
        names = [e.name for e in entities]
        blocks = [
            f"**Comparaison R1 — {names[0]} vs {names[1]}**\n",
            f"- **Population rurale** : {_row_value(rows[0], 'population', _fmt)} vs {_row_value(rows[1], 'population', _fmt)}",
            f"- **Communes rurales** : {_row_value(rows[0], 'rural_communes', _fmt)} vs {_row_value(rows[1], 'rural_communes', _fmt)}",
            f"- **Douars (localisés / non localisés)** : "
            f"{_fmt(rows[0].get('douars'))} ({_fmt(rows[0].get('located'))}/{_fmt(rows[0].get('unlocated'))}) vs "
            f"{_fmt(rows[1].get('douars'))} ({_fmt(rows[1].get('located'))}/{_fmt(rows[1].get('unlocated'))})",
            f"- **Couverture 60 min (localisés)** : {_row_value(rows[0], 'pct_covered_60_winter', _pct)} vs {_row_value(rows[1], 'pct_covered_60_winter', _pct)}",
            f"- **Personnes au-delà de 60 min** : {_row_value(rows[0], 'beyond_60', _fmt)} vs {_row_value(rows[1], 'beyond_60', _fmt)}",
            f"- **EARI moyen** : {_row_value(rows[0], 'mean_eari', lambda v: _fmt(v, 1))} vs {_row_value(rows[1], 'mean_eari', lambda v: _fmt(v, 1))}",
        ]
        valid = [(r, e) for r, e in zip(rows, entities) if r.get("mean_eari") is not None]
        if valid:
            winner, winner_e = max(valid, key=lambda item: float(item[0]["mean_eari"]))
            blocks.append(f"\n**Plus isolée** : {winner_e.name} (EARI moyen {_fmt(winner.get('mean_eari'), 1)}).")
        return ToolResult(
            answer="\n".join(blocks),
            facts={"kind": "province", "rows": rows, "names": names},
            sources=[{"type": "postgis", "name": "r1_villages", "filter": f"province in ({','.join(names)})"}],
            tool_calls=["compare_entities"],
        )

    if kind == "commune":
        rows = [
            db.fetch_one(
                """
                select commune_code, commune_name_fr, province, population, douars,
                       douars_located, douars_unlocated, pct_covered_60_winter,
                       population_beyond_60_winter, mean_eari,
                       equity_intersection_douars, equity_intersection_population,
                       r1_priority_rank, regional_priority_rank
                from r1_communes where commune_code = :code
                """,
                {"code": entity.code},
            )
            for entity in entities
        ]
        names = [
            f"{row.get('commune_name_fr')} ({row.get('province')})" if row and row.get("province") else (row.get("commune_name_fr") if row else entity.name)
            for row, entity in zip(rows, entities)
        ]
        blocks = [
            f"**Comparaison R1 — {names[0]} vs {names[1]}**\n",
            f"- **Population** : {_row_value(rows[0], 'population', _fmt)} vs {_row_value(rows[1], 'population', _fmt)}",
            f"- **Douars** : {_row_value(rows[0], 'douars', _fmt)} vs {_row_value(rows[1], 'douars', _fmt)}",
            f"- **Douars non localisés** : {_row_value(rows[0], 'douars_unlocated', _fmt)} vs {_row_value(rows[1], 'douars_unlocated', _fmt)}",
            f"- **Couverture 60 min** : {_row_value(rows[0], 'pct_covered_60_winter', _pct)} vs {_row_value(rows[1], 'pct_covered_60_winter', _pct)}",
            f"- **Personnes au-delà de 60 min** : {_row_value(rows[0], 'population_beyond_60_winter', _fmt)} vs {_row_value(rows[1], 'population_beyond_60_winter', _fmt)}",
            f"- **EARI moyen** : {_row_value(rows[0], 'mean_eari', lambda v: _fmt(v, 1))} vs {_row_value(rows[1], 'mean_eari', lambda v: _fmt(v, 1))}",
            f"- **Rang TTH** : {_row_value(rows[0], 'regional_priority_rank', _fmt)} vs {_row_value(rows[1], 'regional_priority_rank', _fmt)}",
            f"- **Groupe d'équité (douars)** : {_row_value(rows[0], 'equity_intersection_douars', _fmt)} vs {_row_value(rows[1], 'equity_intersection_douars', _fmt)}",
            f"- **Groupe d'équité (personnes)** : {_row_value(rows[0], 'equity_intersection_population', _fmt)} vs {_row_value(rows[1], 'equity_intersection_population', _fmt)}",
        ]
        valid = [(row, entity) for row, entity in zip(rows, entities) if row and row.get("mean_eari") is not None]
        if valid:
            winner, winner_entity = max(valid, key=lambda item: float(item[0]["mean_eari"]))
            blocks.append(
                f"\n**Plus isolée** : {winner_entity.name} (EARI moyen {_fmt(winner.get('mean_eari'), 1)})."
            )
        blocks.append("\nLes douars non localisés sont exclus des temps ; les communes urbaines ne portent pas d'indicateur R1.")
        return ToolResult(
            answer="\n".join(blocks),
            facts={"kind": "commune", "rows": rows, "names": names},
            sources=[
                {"type": "postgis", "name": "r1_communes",
                 "filter": "commune_code in (" + ",".join(e.code for e in entities) + ")"}
            ],
            tool_calls=["compare_entities"],
        )

    if kind == "douar":
        rows = [
            db.fetch_one(
                """
                select douar_code, douar_name_ar, commune_code, commune_name_fr, province,
                       population, eari, eari_rank, regional_eari_rank, time_health_winter_min,
                       time_primary_school_winter_min, vulnerability_pct,
                       service_bundle, geolocation_confidence, lat, lon, reasons_winter
                from r1_villages where douar_code = :code
                """,
                {"code": entity.code},
            )
            for entity in entities
        ]
        names = [row.get("douar_name_ar") if row else entity.name for row, entity in zip(rows, entities)]
        blocks = [
            f"**Comparaison R1 — {names[0]} vs {names[1]}**\n",
            f"- **Province / Commune** : "
            f"{(rows[0].get('province') + ' / ' + (rows[0].get('commune_name_fr') or '—')) if rows[0] else '—'} vs "
            f"{(rows[1].get('province') + ' / ' + (rows[1].get('commune_name_fr') or '—')) if rows[1] else '—'}",
            f"- **Population** : {_row_value(rows[0], 'population', _fmt)} vs {_row_value(rows[1], 'population', _fmt)}",
            f"- **EARI** : {_row_value(rows[0], 'eari', lambda v: _fmt(v, 1))} vs {_row_value(rows[1], 'eari', lambda v: _fmt(v, 1))}",
            f"- **Rang EARI (TTH)** : {_row_value(rows[0], 'regional_eari_rank', _fmt)} vs {_row_value(rows[1], 'regional_eari_rank', _fmt)}",
            f"- **Santé hiver** : {_row_value(rows[0], 'time_health_winter_min', _min)} vs {_row_value(rows[1], 'time_health_winter_min', _min)}",
            f"- **École primaire** : {_row_value(rows[0], 'time_primary_school_winter_min', _min)} vs {_row_value(rows[1], 'time_primary_school_winter_min', _min)}",
            f"- **Vulnérabilité** : {_row_value(rows[0], 'vulnerability_pct', lambda v: _pct(100 * float(v)))} vs {_row_value(rows[1], 'vulnerability_pct', lambda v: _pct(100 * float(v)))}",
            f"- **Panier de services** : {_row_value(rows[0], 'service_bundle', lambda v: _fmt(v) + '/5')} vs {_row_value(rows[1], 'service_bundle', lambda v: _fmt(v) + '/5')}",
            f"- **Confiance** : {_row_value(rows[0], 'geolocation_confidence', _conf)} vs {_row_value(rows[1], 'geolocation_confidence', _conf)}",
        ]
        valid = [(row, entity) for row, entity in zip(rows, entities) if row and row.get("eari") is not None]
        if valid:
            winner, winner_entity = max(valid, key=lambda item: float(item[0]["eari"]))
            blocks.append(
                f"\n**Plus isolé** : {winner_entity.name} (EARI {_fmt(winner.get('eari'), 1)})."
            )
        blocks.append("\nLes douars non localisés n'ont pas de temps Stage 05 ; ils ne sont pas traités comme 0 min.")
        return ToolResult(
            answer="\n".join(blocks),
            facts={"kind": "douar", "rows": rows, "names": names},
            sources=[
                {"type": "postgis", "name": "r1_villages",
                 "filter": "douar_code in (" + ",".join(e.code for e in entities) + ")"}
            ],
            tool_calls=["compare_entities"],
            map_focus=_points_map([row for row in rows if row]),
        )

    return ToolResult(
        answer="Je peux comparer deux douars ou deux communes.",
        tool_calls=["compare_entities"],
    )


def _resolve_r1_entity(
    entity: Entity | None, text_norm: str
) -> tuple[Entity | None, ToolResult | None]:
    """Ensure commune entities belong to r1_communes (rural TTH), guarding urban municipalities."""
    if entity is None:
        return None, None
    if entity.kind == "province":
        return entity, None
    if entity.kind != "commune" or entity.in_r1:
        return entity, None
    if entity._name_norm == "chefchaouen" and "commune" not in text_norm.split():
        return None, None
    scope_info = knowledge.get_scope()
    return None, ToolResult(
        answer=(
            f"**{entity.name}**"
            + (f" ({entity.province})" if entity.province and entity.province != entity.name else "")
            + f" est une commune urbaine : les indicateurs R1/EARI couvrent les **{scope_info['tth_rural_communes']} communes rurales** "
            "de la région TTH (hors communes urbaines)."
        ),
        facts={"commune_code": entity.code, "outside_rural_r1": True},
        sources=[{"type": "postgis", "name": "tth_communes", "filter": f"commune_code={entity.code}"}],
        tool_calls=["urban_commune_guard"],
    )


def _scope_filter(intent: Intent, entity: Entity | None) -> tuple[str | None, str]:
    """Return (target_province, scope_label) for rankings and aggregates."""
    if entity is not None and entity.kind == "province":
        prov = entity.name
        label = f" dans le pilote ({prov})" if intent.params.get("scope") == "pilot" else f" à {prov}"
        return prov, label
    if intent.params.get("scope") == "pilot":
        return "Chefchaouen", " dans le pilote Chefchaouen"
    if intent.params.get("province"):
        prov = str(intent.params["province"])
        return prov, f" à {prov}"
    return None, " dans la région TTH"


def ranking(intent: Intent) -> ToolResult:
    metric = intent.params.get("metric", "eari")
    n = intent.params.get("top_n", 5)
    confidence = intent.params.get("confidence", "located")
    text_norm = normalize(intent.raw)
    entity, outside_res = _resolve_r1_entity(intent.entity, text_norm)
    if outside_res is not None:
        return outside_res

    target_prov, prov_label = _scope_filter(intent, entity)
    if intent.params.get("scope") == "pilot" and entity is not None and entity.kind != "province":
        pass  # commune within Chefchaouen pilot

    if intent.params.get("ranking_target") == "commune" or (
        (entity is None or entity.kind == "province") and "commune" in intent.raw.lower()
    ):
        want_priority = "prioritaire" in intent.raw.lower()
        if target_prov:
            order_col = "r1_priority_rank" if want_priority else "mean_eari"
            order_dir = "asc" if order_col == "r1_priority_rank" else "desc"
            where_sql = "where province = :province and mean_eari is not null"
            params: dict[str, Any] = {"n": n, "province": target_prov}
        else:
            order_col = "regional_priority_rank" if want_priority else "mean_eari"
            order_dir = "asc" if order_col == "regional_priority_rank" else "desc"
            where_sql = "where mean_eari is not null"
            params = {"n": n}
        rows = db.fetch_all(
            f"""
            select commune_code, commune_name_fr, province, r1_priority_rank,
                   regional_priority_rank, population,
                   population_beyond_60_winter, pct_covered_60_winter, mean_eari,
                   equity_intersection_douars, equity_intersection_population
            from r1_communes
            {where_sql}
            order by {order_col} {order_dir} nulls last
            limit :n
            """,
            params,
        )
        lines = "\n".join(
            f"{i}. **{r['commune_name_fr']}**"
            + (f" ({r['province']})" if not target_prov and r.get("province") else "")
            + f" — EARI moyen {_fmt(r.get('mean_eari'), 1)}, "
            f"{_fmt(r.get('population_beyond_60_winter'))} personnes au-delà de 60 min, "
            f"couverture {_pct(r.get('pct_covered_60_winter'))}"
            for i, r in enumerate(rows, 1)
        )
        ranking_label = "priorité R1" if want_priority else "EARI moyen"
        return ToolResult(
            answer=f"Top {len(rows)} communes par {ranking_label}{prov_label} :\n\n{lines}",
            facts={"ranking": "communes", "province": target_prov, "order_col": order_col, "rows": rows},
            sources=[{"type": "postgis", "name": "r1_communes", "filter": f"province={target_prov}" if target_prov else None}],
            tool_calls=["ranking_communes"],
        )

    col = _require_identifier(
        {
            "eari": "eari",
            "old": "isolation_score_winter",
            "health": "time_health_winter_min",
            "school": "time_primary_school_winter_min",
            "hospital": "time_hospital_winter_min",
            "road": "time_road_winter_min",
        }.get(metric, "eari"),
        _ALLOWED_VILLAGE_RANK_COLS,
        "village ranking column",
    )
    where = [f"{col} is not null"]
    params: dict[str, Any] = {"n": n}
    if confidence == "high":
        where.append("geolocation_confidence = 'high'")
    elif confidence == "located":
        where.append("lat is not null")
    if entity is not None and entity.kind == "commune":
        where.append("commune_code = :commune_code")
        params["commune_code"] = entity.code
        scope_text = f" à {entity.name}"
    elif entity is not None and entity.kind == "douar":
        where.append("douar_code = :douar_code")
        params["douar_code"] = entity.code
        scope_text = f" ({entity.name})"
    elif target_prov:
        where.append("province = :province")
        params["province"] = target_prov
        scope_text = prov_label
    else:
        scope_text = prov_label

    rows = db.fetch_all(
        f"""
        select douar_code, douar_name_ar, commune_code, commune_name_fr, province, population,
               eari, eari_rank, regional_eari_rank, time_health_winter_min,
               time_primary_school_winter_min, geolocation_confidence, lat, lon,
               vulnerability_pct, access_deficit, seasonal_penalty, capacity_gap,
               reasons_winter
        from r1_villages
        where {' and '.join(where)}
        order by {col} desc nulls last
        limit :n
        """,
        params,
    )
    labels = {"eari": "EARI", "old": "ancien score", "health": "temps santé hiver",
              "school": "temps école", "hospital": "temps hôpital", "road": "marche route"}
    header = f"Top {len(rows)} douars" if len(rows) != 1 else "Top 1 douar"
    lines: list[str] = []
    for i, row in enumerate(rows, 1):
        loc_bits = (
            f"{row.get('commune_name_fr')}, {row.get('province')}"
            if not target_prov and not (entity and entity.kind == "commune") and row.get("province")
            else f"{row.get('commune_name_fr')}"
        )
        line = (
            f"{i}. **{row.get('douar_name_ar') or row['douar_code']}** "
            f"({loc_bits}) — "
            f"{labels.get(metric, metric)} "
            f"{(_fmt(row.get(col), 1) if col != 'eari' else _fmt(row.get('eari'), 1))}"
            + (f", {_min(row.get('time_health_winter_min'))} santé" if metric == "eari" else "")
            + f", {_fmt(row.get('population'))} hab."
        )
        lines.append(line)
        if metric == "eari" and i <= 3 and row.get("access_deficit") is not None:
            vulnerability = (
                _pct(100 * float(row["vulnerability_pct"]))
                if row.get("vulnerability_pct") is not None
                else "—"
            )
            lines.append(
                f"   _Pourquoi_ : déficit {_fmt(row.get('access_deficit'), 2)} · "
                f"saisonnalité {_fmt(row.get('seasonal_penalty'), 2)} · "
                f"capacité {_fmt(row.get('capacity_gap'), 2)} · "
                f"vulnérabilité {vulnerability}"
            )
    text_lines = "\n".join(lines)
    return ToolResult(
        answer=(
            f"{header} par {labels.get(metric, metric)}"
            f"{' (localisés)' if confidence == 'located' else ''}"
            f"{scope_text} :\n\n{text_lines}\n\n"
            "Les douars non localisés sont exclus de ce classement."
        ),
        facts={"ranking": metric, "province": target_prov, "rows": rows},
        sources=[{"type": "postgis", "name": "r1_villages", "filter": f"province={target_prov}" if target_prov else None}],
        tool_calls=["ranking_douars"],
        map_focus=_points_map(rows),
    )





def _has_time_phrase(text_norm: str, *, include_access: bool = False) -> bool:
    if re.search(r"\b\d+\s*min(?:utes?)?\b", text_norm):
        return True
    markers = [
        "au-dela", "depasse", "moins de", "dans le seuil", "couverture",
        "couvre", "minutes", "seuil", "beyond", "under ", "within ",
        "coverage", "covered", "threshold", "travel time",
    ]
    if include_access:
        markers.extend(("temps", "acces"))
    return any(marker in text_norm for marker in markers)


def aggregate(intent: Intent) -> ToolResult:
    raw_entity = intent.entity
    service = intent.params.get("service", "health")
    threshold = int(intent.params.get("threshold") or SERVICE_THRESHOLDS[service])
    text = intent.raw.lower()
    text_norm = normalize(intent.raw)

    wants_unlocated = any(
        w in text_norm for w in ("non localis", "sans coordonnee", "sans coordonnees",
                                 "unlocated", "not located", "without coordinates")
    )
    wants_located = (not wants_unlocated) and any(
        w in text_norm for w in ("localis", "geolocalis", "located")
    )

    has_time_context_for_count = _has_time_phrase(text_norm, include_access=True)
    facility_count = (
        ("combien" in text_norm or "how many" in text_norm)
        and any(w in text_norm for w in ("centre de sante", "centres de sante", "centre sante",
                                         "centres sante", "hopital", "hopitaux", "ecole", "ecoles",
                                         "college", "colleges", "etablissement", "etablissements",
                                         "health centre", "health center",
                                         "health centers", "hospital", "hospitals", "school",
                                         "schools", "facility", "facilities"))
        and not has_time_context_for_count
    )
    if facility_count:
        facility_type = {
            "health": "health_centre",
            "school": "primary_school",
            "college": "college",
            "hospital": "hospital",
            "road": "health_centre",
        }[service]
        labels = {
            "health_centre": "centres de santé",
            "primary_school": "écoles primaires",
            "college": "collèges",
            "hospital": "hôpitaux",
        }
        label = labels[facility_type]
        scope_info = knowledge.get_scope()
        if (
            raw_entity is not None
            and raw_entity.kind == "commune"
            and not (raw_entity._name_norm == "chefchaouen" and "commune" not in text_norm.split())
        ):
            row = db.fetch_one(
                """
                select count(*) filter (where commune_code = :commune_code) as commune_count,
                       count(*) filter (where province = 'Chefchaouen') as chefchaouen,
                       count(*) as total
                from facilities_tth where type = :type
                """,
                {"type": facility_type, "commune_code": raw_entity.code},
            ) or {}
            return ToolResult(
                answer=(
                    f"**{raw_entity.name}** compte **{_fmt(row.get('commune_count'))} {label}** "
                    f"dans `facilities_tth` (sur {_fmt(row.get('chefchaouen'))} à Chefchaouen "
                    f"et {_fmt(row.get('total'))} dans la région TTH)."
                ),
                facts={**row, "facility_type": facility_type, "commune_code": raw_entity.code},
                sources=[{"type": "postgis", "name": "facilities_tth",
                          "filter": f"type={facility_type},commune_code={raw_entity.code}"}],
                tool_calls=["count_facilities"],
            )
        target_fac_prov = (
            raw_entity.name
            if raw_entity is not None and raw_entity.kind == "province"
            else intent.params.get("province")
        )
        if target_fac_prov:
            row = db.fetch_one(
                """
                select count(*) filter (where province = :province) as province_count,
                       count(*) as total
                from facilities_tth where type = :type
                """,
                {"type": facility_type, "province": target_fac_prov},
            ) or {}
            return ToolResult(
                answer=(
                    f"La province de **{target_fac_prov}** compte **{_fmt(row.get('province_count'))} {label}** "
                    f"dans `facilities_tth` (sur **{_fmt(row.get('total'))}** dans toute la région TTH)."
                ),
                facts={**row, "facility_type": facility_type, "province": target_fac_prov},
                sources=[{"type": "postgis", "name": "facilities_tth",
                          "filter": f"type={facility_type},province={target_fac_prov}"}],
                tool_calls=["count_facilities"],
            )
        row = db.fetch_one(
            """
            select count(*) as total,
                   count(*) filter (where province = 'Chefchaouen') as chefchaouen,
                   count(*) filter (where commune_code in (select commune_code from r1_communes where province = 'Chefchaouen')) as pilot
            from facilities_tth where type = :type
            """,
            {"type": facility_type},
        ) or {}
        return ToolResult(
            answer=(
                f"La base TTH contient **{_fmt(row.get('total'))} {label}** (`facilities_tth`), "
                f"dont **{_fmt(row.get('chefchaouen'))}** à Chefchaouen "
                f"({_fmt(row.get('pilot'))} dans les {scope_info['communes']} communes du pilote)."
            ),
            facts={**row, "facility_type": facility_type},
            sources=[{"type": "postgis", "name": "facilities_tth", "filter": f"type={facility_type}"}],
            tool_calls=["count_facilities"],
        )

    entity, outside_res = _resolve_r1_entity(raw_entity, text_norm)
    if outside_res is not None:
        return outside_res

    target_prov, prov_label = _scope_filter(intent, entity)
    is_explicit_pilot = intent.params.get("scope") == "pilot"

    if (
        "commune" in text
        and "douar" not in text
        and not (entity and entity.kind == "commune")
        and ("combien" in text or "how many" in text)
        and not any(
            w in text for w in ("personne", "habitant", "population", "temps", "min",
                                "people", "inhabitants", "beyond", "minutes", "coverage")
        )
    ):
        scope_info = knowledge.get_scope()
        if is_explicit_pilot:
            n = scope_info["communes"]
            return ToolResult(
                answer=f"Le pilote de Chefchaouen compte **{n} communes rurales**.",
                facts={"communes": n, "scope": "pilot", "province": "Chefchaouen"},
                sources=[{"type": "postgis", "name": "r1_communes", "filter": "province=Chefchaouen"}],
                tool_calls=["count_communes"],
            )
        if target_prov:
            t_row = db.fetch_one(
                """
                select count(*) as total,
                       count(*) filter (where commune_type = 'rural') as rural,
                       count(*) filter (where commune_type = 'urban') as urban
                from tth_communes where province = :province
                """,
                {"province": target_prov},
            ) or {}
            return ToolResult(
                answer=(
                    f"La province de **{target_prov}** compte **{_fmt(t_row.get('total'))} communes** "
                    f"dans `tth_communes` (**{_fmt(t_row.get('rural'))} rurales** avec indicateurs R1 "
                    f"et **{_fmt(t_row.get('urban'))} urbaines**)."
                ),
                facts={**t_row, "scope": "province", "province": target_prov},
                sources=[{"type": "postgis", "name": "tth_communes", "filter": f"province={target_prov}"}],
                tool_calls=["count_communes"],
            )
        row = db.fetch_one(
            """
            select count(*) as total,
                   count(*) filter (where commune_type = 'rural') as rural,
                   count(*) filter (where commune_type = 'urban') as urban
            from tth_communes
            """
        ) or {}
        return ToolResult(
            answer=(
                f"La région Tanger-Tétouan-Al Hoceima compte **{_fmt(row.get('total'))} communes** "
                f"dans `tth_communes` (**{_fmt(row.get('rural'))} rurales** dans `r1_communes` et "
                f"**{_fmt(row.get('urban'))} urbaines** ; le pilote de Chefchaouen couvre "
                f"**{scope_info['communes']} communes**)."
            ),
            facts={**row, "scope": "tth"},
            sources=[{"type": "postgis", "name": "tth_communes"}],
            tool_calls=["count_communes"],
        )

    if "douar" in text and ("combien" in text or "how many" in text) and not any(
        w in text for w in ("personne", "habitant", "population", "temps", "min",
                            "people", "inhabitants", "beyond", "minutes", "coverage")
    ):
        where = ["1=1"]
        params: dict[str, Any] = {}
        scope = prov_label
        if entity and entity.kind == "commune":
            where.append("commune_code = :commune_code")
            params["commune_code"] = entity.code
            scope = f" à **{entity.name}**"
        elif target_prov:
            where.append("province = :province")
            params["province"] = target_prov
        row = db.fetch_one(
            f"""
            select count(*) as douars,
                   count(*) filter (where lat is not null) as located,
                   count(*) filter (where lat is null) as unlocated,
                   sum(population) as population,
                   sum(population) filter (where lat is null) as unlocated_population
            from r1_villages where {' and '.join(where)}
            """,
            params,
        ) or {}
        if wants_unlocated:
            answer = (
                f"Il y a **{_fmt(row.get('unlocated'))} douars non localisés**{scope} "
                f"({_fmt(row.get('unlocated_population'))} habitants, sur {_fmt(row.get('douars'))} douars au total). "
                "Ils n'ont ni coordonnées fiables ni temps Stage 05 et sont exclus des agrégats de temps."
            )
        elif wants_located:
            answer = (
                f"Il y a **{_fmt(row.get('located'))} douars localisés**{scope} "
                f"(sur {_fmt(row.get('douars'))} douars au total)."
            )
        else:
            prefix = (
                f"**{entity.name}**"
                if entity and entity.kind == "commune"
                else (f"La province de **{target_prov}**" if target_prov else "La région Tanger-Tétouan-Al Hoceima")
            )
            answer = (
                f"{prefix} compte **{_fmt(row.get('douars'))} douars**, dont "
                f"**{_fmt(row.get('located'))} localisés** et "
                f"**{_fmt(row.get('unlocated'))} non localisés**."
            )
            if not target_prov and not (entity and entity.kind == "commune"):
                scope_info = knowledge.get_scope()
                answer += f" (Le pilote de Chefchaouen couvre **{scope_info['douars']}** douars.)"
        return ToolResult(
            answer=answer,
            facts={**row, "scope": "tth" if not target_prov and not (entity and entity.kind == "commune") else ("pilot" if is_explicit_pilot else "filtered"), "province": target_prov},
            sources=[{"type": "postgis", "name": "r1_villages", "filter": f"province={target_prov}" if target_prov else None}],
            tool_calls=["count_douars"],
        )

    population_only = any(
        w in text for w in ("population", "habitants", "personnes", "people", "inhabitants")
    )
    has_time_context = _has_time_phrase(text_norm, include_access=False)
    if population_only and not has_time_context:
        wants_unlocated = any(
            w in text for w in ("non localis", "non-localis", "sans coordonnee",
                                "sans coordonnées", "unlocated", "not located",
                                "without coordinates")
        )
        wants_located = (not wants_unlocated) and any(
            w in text for w in ("localis", "geolocalis", "géolocalis", "located")
        )
        where = ["1=1"]
        params: dict[str, Any] = {}
        if entity is not None and entity.kind == "commune":
            where.append("commune_code = :commune_code")
            params["commune_code"] = entity.code
            scope = f" à {entity.name}"
        elif entity is not None and entity.kind == "douar":
            where.append("douar_code = :douar_code")
            params["douar_code"] = entity.code
            scope = f" ({entity.name})"
        elif target_prov:
            where.append("province = :province")
            params["province"] = target_prov
            scope = prov_label
        else:
            scope = prov_label
        if wants_unlocated:
            where.append("lat is null")
        elif wants_located:
            where.append("lat is not null")
        row = db.fetch_one(
            f"""
            select count(*) as n, sum(population) as population,
                   sum(population) filter (where lat is not null) as located_population,
                   sum(population) filter (where lat is null) as unlocated_population
            from r1_villages where {' and '.join(where)}
            """,
            params,
        ) or {}
        if wants_unlocated:
            answer = (
                f"Les **{_fmt(row.get('n'))} douars non localisés**{scope} représentent "
                f"**{_fmt(row.get('population'))} habitants**. Ils n'ont ni coordonnées fiables "
                "ni temps Stage 05 : ils sont exclus des agrégats de temps et ne sont jamais "
                "comptés comme 0 min."
            )
        elif wants_located:
            answer = (
                f"Les **{_fmt(row.get('n'))} douars localisés**{scope} représentent "
                f"**{_fmt(row.get('population'))} habitants**. Ils constituent la base des "
                "agrégats de temps d'accès."
            )
        else:
            answer = (
                f"Population{scope} : **{_fmt(row.get('population'))} habitants** "
                f"({_fmt(row.get('n'))} douars). "
                f"Dont {_fmt(row.get('located_population'))} dans des douars localisés et "
                f"{_fmt(row.get('unlocated_population'))} dans des douars non localisés."
            )
        return ToolResult(
            answer=answer,
            facts={**row, "population_only": True, "province": target_prov,
                   "population_filter": "unlocated" if wants_unlocated else ("located" if wants_located else "all")},
            sources=[{"type": "postgis", "name": "r1_villages", "filter": f"province={target_prov}" if target_prov else None}],
            tool_calls=["aggregate_population"],
        )

    if service not in SERVICE_TIME_COLUMNS:
        raise ValueError(f"Invalid service: {service!r}")
    time_col = _require_identifier(
        SERVICE_TIME_COLUMNS[service],
        _ALLOWED_TIME_COLS,
        "service time column",
    )
    where = ["1=1"]
    params: dict[str, Any] = {"threshold": threshold}
    if entity is not None and entity.kind == "commune":
        where.append("commune_code = :commune_code")
        params["commune_code"] = entity.code
        scope = f" à {entity.name}"
    elif entity is not None and entity.kind == "douar":
        where.append("douar_code = :douar_code")
        params["douar_code"] = entity.code
        scope = f" ({entity.name})"
    elif target_prov:
        where.append("province = :province")
        params["province"] = target_prov
        scope = prov_label
    else:
        scope = prov_label
    if "confiance" in text or "confidence" in text:
        rows = db.fetch_all(
            f"""
            select geolocation_confidence as confidence, count(*) as n,
                   sum(population) as population,
                   sum(population) filter (where {time_col} <= :threshold) as covered,
                   sum(population) filter (where {time_col} > :threshold) as beyond,
                   count(*) filter (where {time_col} is null) as missing
            from r1_villages where {' and '.join(where)}
            group by geolocation_confidence order by geolocation_confidence
            """,
            params,
        )
        lines = "\n".join(
            f"- **{_conf(r['confidence'])}** : {_fmt(r['n'])} douars, {_fmt(r['population'])} hab., "
            f"{_fmt(r['beyond'])} au-delà, {_fmt(r['covered'])} dans le seuil"
            for r in rows
        )
        return ToolResult(
            answer=f"Répartition par confiance pour le seuil {threshold} min{scope} :\n\n{lines}",
            facts={"groups": rows, "threshold": threshold, "service": service, "province": target_prov},
            sources=[{"type": "postgis", "name": "r1_villages"}],
            tool_calls=["aggregate_by_confidence"],
        )

    row = db.fetch_one(
        f"""
        select count(*) as n, coalesce(sum(population), 0) as population,
               coalesce(sum(population) filter (where {time_col} <= :threshold), 0) as covered,
               coalesce(sum(population) filter (where {time_col} > :threshold), 0) as beyond,
               count(*) filter (where {time_col} is null) as missing_n,
               coalesce(sum(population) filter (where {time_col} is null), 0) as missing_pop
        from r1_villages where {' and '.join(where)}
        """,
        params,
    ) or {}
    located_pop = float(row.get("covered") or 0) + float(row.get("beyond") or 0)
    pct_covered = (100 * float(row.get("covered") or 0) / located_pop) if located_pop else None
    label = SERVICE_LABELS[service]
    answer = (
        f"Pour le seuil de **{threshold} min** ({label}){scope} :\n\n"
        f"- **{_fmt(row.get('beyond'))} personnes** sont au-delà du seuil ; "
        f"**{_fmt(row.get('covered'))}** sont dans le seuil.\n"
        f"- Couverture parmi les douars localisés : **{_pct(pct_covered)}** "
        f"(base {_fmt(located_pop)} habitants).\n"
        f"- **{_fmt(row.get('missing_n'))} douars non localisés** "
        f"({_fmt(row.get('missing_pop'))} habitants) n'ont pas de temps calculé et sont exclus ; "
        "ils ne sont pas comptés comme 0 min."
    )
    return ToolResult(
        answer=answer,
        facts={**row, "threshold": threshold, "service": service, "coverage_pct": pct_covered, "province": target_prov},
        sources=[{"type": "postgis", "name": "r1_villages", "filter": f"threshold={threshold}" + (f",province={target_prov}" if target_prov else "")}],
        tool_calls=["aggregate_coverage"],
    )


def _constraint_summary(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "Aucun site sélectionné."
    statuses = {}
    for row in rows:
        key = row.get("constraint_status") or "inconnu"
        statuses[key] = statuses.get(key, 0) + 1
    return ", ".join(f"{k} : {v}" for k, v in sorted(statuses.items()))


def scenario(intent: Intent) -> ToolResult:
    service = intent.params.get("service") or "health"
    if service not in SCENARIO_CONFIG:
        raise ValueError(f"Invalid scenario service: {service!r}")
    cfg = SCENARIO_CONFIG[service]
    plan_table = _require_identifier(cfg["plans"], _ALLOWED_PLAN_TABLES, "plan table")
    site_table = _require_identifier(cfg["sites"], _ALLOWED_SITE_TABLES, "site table")
    budgets = PLAN_BUDGETS[service]
    thresholds = PLAN_THRESHOLDS[service]
    budget = intent.params.get("budget")
    threshold = int(intent.params.get("threshold") or (60 if service == "health" else 30))
    objective = intent.params.get("objective")
    compare = bool(intent.params.get("compare")) or objective == ""

    if budget is None:
        example = (
            "« plan 8M/60 équilibré »"
            if service == "health"
            else "« plan écoles 4M/30 équilibré »"
        )
        label = "santé" if service == "health" else "scolaires"
        return ToolResult(
            answer=(
                f"Scénarios {label} disponibles : budgets {', '.join(_mad(b) for b in budgets)} ; "
                f"seuils {', '.join(str(t) + ' min' for t in thresholds)}. "
                f"Précisez un budget et un seuil, par exemple {example}."
            ),
            facts={"budgets": budgets, "thresholds": thresholds},
            tool_calls=["scenario_options"],
        )
    requested_budget = budget
    requested_threshold = threshold
    if budget not in budgets:
        nearest = min(budgets, key=lambda b: abs(b - budget))
        budget = nearest
    if threshold not in thresholds:
        threshold = min(thresholds, key=lambda t: abs(t - threshold))
    adjustments = []
    if requested_budget != budget:
        adjustments.append(f"budget demandé {_mad(requested_budget)} ajusté au palier {_mad(budget)}")
    if requested_threshold != threshold:
        adjustments.append(f"seuil demandé {requested_threshold} min ajusté à {threshold} min")

    explicit_prov = intent.params.get("province") or (
        intent.entity.name if intent.entity and intent.entity.kind == "province" else None
    )
    province = str(explicit_prov) if explicit_prov else "Chefchaouen"
    params = {"budget": budget, "threshold": threshold, "province": province}
    if objective and not compare:
        rows = db.fetch_all(
            f"select * from {plan_table} where budget_mad=:budget and threshold_min=:threshold and lower(province)=lower(:province) and objective=:objective",
            {**params, "objective": objective},
        )
    else:
        rows = db.fetch_all(
            f"select * from {plan_table} where budget_mad=:budget and threshold_min=:threshold and lower(province)=lower(:province) order by objective",
            params,
        )
    if not rows:
        return ToolResult(
            answer=f"Je ne trouve pas de plan pour {province} à ce budget et ce seuil.",
            facts=params, tool_calls=["scenario_lookup"],
        )
    plan_ids = [r["plan_id"] for r in rows]
    sites = db.fetch_all(
        f"select * from {site_table} where plan_id = any(:plans) and lower(province)=lower(:province) order by plan_id, site_id",
        {"plans": plan_ids, "province": province},
    )
    sites_by_plan: dict[str, list[dict[str, Any]]] = {}
    for site in sites:
        sites_by_plan.setdefault(str(site["plan_id"]), []).append(site)

    lines = []
    for row in rows:
        obj = row.get("objective")
        unit = cfg["unit"]
        reached = (
            f"**{_fmt(row.get(cfg['reached']))} {unit} couverts**"
            if service == "school"
            else f"**{_fmt(row.get(cfg['reached']))} personnes couvertes**"
        )
        line = (
            f"- **{row.get('display_name') or obj}** : couverture "
            f"{_pct(row.get('coverage_before_pct'))} → {_pct(row.get('coverage_after_pct'))} "
            f"(+{_fmt(row.get('coverage_gain_pp'), 2)} pp), "
            f"{reached}, dont **{_fmt(row.get(cfg['vulnerable']))} vulnérables**"
        )
        if row.get(cfg["cost"]) is not None:
            line += f", coût {_mad(row.get(cfg['cost']))}/{unit[:-1] if unit.endswith('s') else unit}."
        else:
            line += "."
        st = sites_by_plan.get(row["plan_id"], [])
        if st:
            site_bits = [
                f"{site['site_id']} ({site.get('commune_name_fr') or '—'}, "
                f"{site.get('constraint_status') or 'inconnu'})"
                for site in st
            ]
            line += f" Sites : {', '.join(site_bits)}."
        elif int(row.get("sites_selected") or 0) == 0:
            line += " Sites : aucun nouveau site nécessaire (couverture cible déjà atteinte ou contrainte inchangée)."
        lines.append(line)
    label = "santé" if service == "health" else "écoles"
    adjustment_note = (
        f"_Note : {'; '.join(adjustments)}._\n\n" if adjustments else ""
    )
    default_note = (
        "\n\n_Par défaut sur Chefchaouen — précisez une des 8 provinces TTH (ex. Al Hoceima, Larache, Tétouan) pour afficher ses scénarios._"
        if not explicit_prov
        else ""
    )
    answer = (
        f"**Plans {label} ({province}) — {_mad(budget)} / {threshold} min**"
        f"{' (comparaison des trois objectifs)' if compare else ''} :\n\n"
        + adjustment_note
        + "\n".join(lines)
        + "\n\nCe sont des options sous un scénario, pas une recommandation de construction. "
        "Les coûts sont des hypothèses de capital (personnel, foncier et capacité non inclus)."
        + default_note
    )
    map_focus = _points_map([s for st in sites_by_plan.values() for s in st])
    facts_out: dict[str, Any] = {"province": province, "plans": rows, "sites": sites}
    if adjustments:
        facts_out["adjusted_from"] = {
            "budget": requested_budget,
            "threshold": requested_threshold,
        }
    return ToolResult(
        answer=answer,
        facts=facts_out,
        sources=[{"type": "postgis", "name": cfg["plans"], "filter": f"province={province},budget={budget},threshold={threshold}"}],
        tool_calls=["scenario_lookup"],
        map_focus=map_focus,
    )


def metrics(intent: Intent) -> ToolResult:
    target_prov = intent.params.get("province")
    s = knowledge.metrics_summary(province=target_prov)
    scope = s.get("scope", {})
    lines = []
    if target_prov and s.get("province_m1_mae") is not None:
        prov_cov = (
            _pct(100 * s["province_m1_cov80"])
            if s.get("province_m1_cov80") is not None
            else "non disponible"
        )
        lines.append(
            f"**M1 — {target_prov}** (modèle pooled TTH évalué localement) : "
            f"MAE {_min(s.get('province_m1_mae'))}, R² {_fmt(s.get('province_m1_r2'), 2)}, "
            f"couverture 80 % {prov_cov}."
        )
    else:
        if s.get("m1_tth_mae") is not None:
            lines.append(
                "**M1 — pooled TTH (8 provinces)** : substitut SIG, validation spatiale par commune (5 folds). "
                f"MAE {_fmt(s.get('m1_tth_mae'), 2)} min, R² {_fmt(s.get('m1_tth_r2'), 2)}, "
                f"Spearman {_fmt(s.get('m1_tth_spearman'), 2)}, couverture 80 % {_pct(100 * s['m1_tth_coverage_80'])}."
            )
        lines.append(
            "**M1 — pilote Chefchaouen** : "
            f"MAE {_min(s.get('m1_mae'))}, R² {_fmt(s.get('m1_r2'), 2)}, "
            f"couverture 80 % {_pct(100 * s.get('m1_coverage_80')) if s.get('m1_coverage_80') is not None else 'non disponible'}."
        )
    if s.get("m1_regional_mae") is not None:
        reg_cov = (
            _pct(100 * s["m1_regional_coverage_80"])
            if s.get("m1_regional_coverage_80") is not None
            else "non disponible"
        )
        lines.append(
            f"**M1 diagnostic régional (sans distance OSM)** : MAE {_fmt(s.get('m1_regional_mae'), 2)} min, "
            f"R² {_fmt(s.get('m1_regional_r2'), 3)}, couverture 80 % {reg_cov} "
            f"({_fmt(s.get('m1_regional_located'))} localisés sur {_fmt(s.get('m1_regional_rows'))} douars — "
            "repérage uniquement)."
        )
    m2_scope = target_prov or "Chefchaouen"
    m2_line = (
        f"**M2 — sites ({m2_scope})** : modèle de présence, pas une optimalité. "
        f"Santé : AUC {_fmt(s.get('m2_auc'), 3)}, AP {_fmt(s.get('m2_ap'), 3)}"
    )
    if s.get("school_auc") is not None:
        m2_line += f" ; écoles : AUC {_fmt(s.get('school_auc'), 3)}, AP {_fmt(s.get('school_ap'), 3)}"
    m2_line += "."
    if target_prov == "M'diq-Fnideq":
        m2_line += " (Seulement 4 centres localisés : score exploratoire.)"
    lines.append(m2_line)
    lines.extend([
        f"**R1/EARI ({m2_scope})** : écart d'isolement {_fmt(s.get('r1_gap_all_pp'), 1)} pp (tous) et "
        f"{_fmt(s.get('r1_gap_high_pp'), 1)} pp (haute confiance) ; "
        f"EARI moyen {_fmt(s.get('eari', {}).get('mean') if isinstance(s.get('eari'), dict) else None, 1)}.",
        f"**Périmètre TTH** : {_fmt(scope.get('tth_douars'))} douars ({_fmt(scope.get('tth_located'))} localisés, "
        f"{_fmt(scope.get('tth_unlocated'))} non localisés = {_fmt(scope.get('tth_unlocated_population'))} hab.) ; "
        f"pilote Chefchaouen : {scope.get('douars')} douars ({scope.get('located')} localisés).",
    ])
    sources = [
        {"type": "model", "name": "m1_village_access_tth"},
        {"type": "model", "name": "m1_village_access"},
        {"type": "model", "name": "m2_site_suitability"},
        {"type": "file", "name": "output/handoff/manifest.json"},
    ]
    if s.get("m1_regional_mae") is not None:
        sources.append({"type": "model", "name": "m1_village_access_tth_regional/regional_metrics.json"})
    if s.get("school_auc") is not None:
        sources.append({"type": "model", "name": "school_site_suitability"})
    return ToolResult(
        answer="\n".join(lines),
        facts=s,
        sources=sources,
        tool_calls=["model_metrics"],
    )


def definition(intent: Intent) -> ToolResult:
    # Exact definition questions should not be diluted by related topics;
    # comparisons need both sides, and broad explanations can use several chunks.
    comparison = intent.params.get("compare") or any(
        w in intent.raw.lower() for w in ("difference", "différence", "versus", " vs ", "compare")
    )
    top_k = 2 if comparison else (1 if intent.name == "definition" else 3)
    items = knowledge.search(intent.raw, top_k=top_k)
    if not items and intent.name == "general":
        return general_fallback(intent)
    if not items:
        return help_result()
    text = "\n\n".join(f"**{i['title']}** — {i['text']}" for i in items)
    raw = intent.raw.lower()
    if comparison and "rai" in raw and "eari" in raw:
        text = (
            "**RAI classique vs EARI** — le RAI classique mesure la présence d'un "
            "équipement ; l'EARI mesure l'accès réel (temps, saisonnalité, capacité) "
            "et sert à prioriser les douars.\n\n" + text
        )
    return ToolResult(
        answer=text,
        facts={"knowledge_ids": [i["id"] for i in items]},
        sources=[{"type": "knowledge", "name": i["title"]} for i in items],
        tool_calls=["knowledge_search"],
        mode="context",
    )


def constraints(intent: Intent) -> ToolResult:
    prov = intent.params.get("province")
    where_sql = "where lower(province) = lower(:province)" if prov else ""
    params = {"province": prov} if prov else {}
    sites = db.fetch_all(
        f"""
        select plan_id, site_id, commune_name_fr, province, constraint_status,
               in_protected_area_osm, in_forest_osm, flood_zone_100yr_jrc,
               flood_zone_500yr_jrc, dist_river_m
        from r2_sites {where_sql} order by province, plan_id, site_id
        """,
        params,
    )
    statuses: dict[str, int] = {}
    by_prov: dict[str, int] = {}
    for s in sites:
        statuses[s.get("constraint_status") or "inconnu"] = statuses.get(s.get("constraint_status") or "inconnu", 0) + 1
        p = s.get("province") or "TTH"
        by_prov[p] = by_prov.get(p, 0) + 1
    line = ", ".join(f"{k} : {v}" for k, v in sorted(statuses.items())) or "aucun site"
    prov_summary = ", ".join(f"{k} ({v})" for k, v in sorted(by_prov.items()))
    protected = sum(1 for s in sites if s.get("in_protected_area_osm"))
    flood = sum(1 for s in sites if s.get("flood_zone_100yr_jrc"))
    scope_txt = f" ({prov})" if prov else f" sur TTH ({prov_summary})"
    return ToolResult(
        answer=(
            f"Les sites R2 portent un `constraint_status`. Sur les {len(sites)} sélections de plans{scope_txt} : "
            f"**{line}**. D-027 exclut les aires protégées et la zone inondable "
            f"100 ans ; ici {protected} site(s) protégé(s) et {flood} site(s) en zone 100 ans "
            "sont sélectionnés. "
            "La forêt, la rivière à 100 m et la zone 500 ans sont des drapeaux, pas des exclusions."
        ),
        facts={"constraints": statuses, "by_province": by_prov, "sites": len(sites), "province": prov},
        sources=[{"type": "postgis", "name": "r2_sites", "filter": f"province={prov}" if prov else None}],
        tool_calls=["constraint_lookup"],
    )


def limits(intent: Intent) -> ToolResult:
    item = next((i for i in knowledge.KNOWLEDGE if i["id"] == "limits"), None)
    text = item["text"] if item else (
        "Le système est validé sur données (desk), pas sur le terrain."
    )
    return ToolResult(
        answer=(
            "**Non — pas au sens d'une validation de terrain.** "
            + text
            + "\n\nUn plan R2 reste une option sous scénario : ce n'est pas une "
            "recommandation de construction."
        ),
        facts={"validation": "desk_only"},
        sources=[{"type": "knowledge", "name": "Limites et validation"}],
        tool_calls=["validation_limits"],
    )


def off_topic(intent: Intent) -> ToolResult:
    return ToolResult(
        answer=(
            "Je suis l'assistant RifAccess : je réponds sur les douars, l'accès aux "
            "services, les scénarios R2, les modèles M1/M2 et les limites du projet. "
            "Je ne peux pas répondre aux questions hors sujet (météo, actualité, etc.)."
        ),
        facts={"off_topic": True},
        sources=[],
        tool_calls=["off_topic_refusal"],
    )


def data_policy(intent: Intent) -> ToolResult:
    return ToolResult(
        answer=(
            "Je ne peux pas exporter les données brutes HCP ou `data_supp` : elles sont "
            "internes et non redistribuables. Je peux fournir des agrégats communaux, "
            "des indicateurs R1/R2 et les tableaux de synthèse du projet. "
            "Pour un besoin de recherche, passez par l'équipe projet et les conditions de licence."
        ),
        facts={"policy": DATA_POLICY},
        sources=[{"type": "policy", "name": "MANIFEST_LOCAL.csv / D-013"}],
        tool_calls=["data_policy"],
    )


def general_fallback(intent: Intent) -> ToolResult:
    return ToolResult(
        answer=knowledge.base_context(),
        facts={"fallback": True, "knowledge_ids": ["project", "scope", "architecture", "limits", "data_policy"]},
        sources=[
            {"type": "knowledge", "name": "RifAccess — objectif du projet"},
            {"type": "knowledge", "name": "Périmètre du pilote"},
            {"type": "knowledge", "name": "Architecture du système"},
            {"type": "knowledge", "name": "Limites et validation"},
        ],
        tool_calls=["llm_fallback"],
        mode="context",
    )


def help_result(prefix: str | None = None) -> ToolResult:
    return ToolResult(
        answer=(
            (prefix or "")
            + "Je peux répondre sur :\n"
            "- un **douar** ou une **commune** (profil, population, temps, EARI, raisons) ;\n"
            "- les **classements** (douars/communes les plus isolés, par EARI ou temps) ;\n"
            "- les **agrégats** (population au-delà d'un seuil, couverture, confiance) ;\n"
            "- les **scénarios R2** santé et écoles (budget, seuil, équité, sites, contraintes) ;\n"
            "- les **modèles M1/M2**, l'EARI, le service bundle, l'ABI et les limites.\n\n"
            "Exemples : « Combien de personnes sont au-delà de 60 min à Tassift ? », "
            "« Top 5 des douars les plus isolés par EARI », "
            "« Quel est le plan 8M/60 équilibré ? », « Qu'est-ce que l'EARI ? »"
        ),
        facts={},
        sources=[],
        tool_calls=["help"],
    )


def dispatch(intent: Intent) -> ToolResult:
    if intent.name == "profile":
        return profile(intent.entity, intent)  # type: ignore[arg-type]
    if intent.name == "compare":
        return compare(intent)
    if intent.name == "ranking":
        return ranking(intent)
    if intent.name == "aggregate":
        return aggregate(intent)
    if intent.name == "scenario":
        return scenario(intent)
    if intent.name == "metrics":
        return metrics(intent)
    if intent.name in {"definition", "general"}:
        return definition(intent)
    if intent.name == "general_fallback":
        return general_fallback(intent)
    if intent.name == "constraints":
        return constraints(intent)
    if intent.name == "data_policy":
        return data_policy(intent)
    if intent.name == "limits":
        return limits(intent)
    if intent.name == "off_topic":
        return off_topic(intent)
    if intent.name == "help":
        return help_result(
            "Je n'ai pas identifié votre question. " if intent.params.get("unrecognized") else None
        )
    return help_result()
