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
    if entity.kind == "commune":
        return commune_profile(entity, intent)
    if entity.kind == "facility":
        return facility_profile(entity, intent)
    return village_profile(entity, intent)


def village_profile(entity: Entity, intent: Intent) -> ToolResult:
    row = db.fetch_one(
        """
        select douar_code, douar_name_ar, commune_code, commune_name_fr, province,
               lat, lon, geolocation_confidence, population, households,
               vulnerability_pct, time_health_winter_min, time_health_summer_min,
               time_primary_school_winter_min, time_college_winter_min,
               time_hospital_winter_min, time_road_winter_min,
               isolation_score_winter, isolated_flag_winter, reasons_winter,
               eari, eari_rank, eari_top20, equity_intersection, service_bundle,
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
        f"- **EARI : {_fmt(row.get('eari'), 1)}/100** (rang {_fmt(row.get('eari_rank'))} ; "
        f"top 20 % : {'oui' if row.get('eari_top20') else 'non'})\n"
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
        f"{' ; source Stage 05' if row.get('m1_pred_winter_min') is not None else ''}\n"
        f"- Raisons : `{row.get('reasons_winter') or '—'}`"
    )
    return ToolResult(
        answer=answer,
        facts={
            "douar_code": row["douar_code"],
            "population": row.get("population"),
            "eari": row.get("eari"),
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
        select commune_code, commune_name_fr, douars, douars_located, douars_unlocated,
               population, population_located, population_unlocated,
               pct_covered_60_winter, population_beyond_60_winter,
               mean_time_health_winter_min, mean_eari, equity_intersection_douars,
               equity_intersection_population, mean_school_eari,
               school_equity_intersection_douars, r1_priority_rank
        from r1_communes where commune_code = :code
        """,
        {"code": entity.code},
    )
    if not row:
        outside = db.fetch_one(
            "select commune_code, commune_name_fr, province from tth_communes where commune_code = :code",
            {"code": entity.code},
        )
        if outside:
            scope_info = knowledge.get_scope()
            province = outside.get("province")
            name = outside.get("commune_name_fr") or entity.name
            suffix = f" ({province})" if province and province != name else ""
            return ToolResult(
                answer=(
                    f"**{name}**{suffix} ne fait pas partie "
                    f"des **{scope_info['communes']} communes du pilote** Stage 05. "
                    "Je ne peux donc pas donner son profil R1 (temps, EARI, couverture). "
                    "Le pilote couvre Chefchaouen ; les autres communes de la région TTH sont "
                    "hors périmètre pour ces indicateurs."
                ),
                facts={"commune_code": entity.code, "outside_pilot": True},
                sources=[{"type": "postgis", "name": "tth_communes", "filter": f"commune_code={entity.code}"}],
                tool_calls=["commune_profile_outside_pilot"],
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
    answer = (
        f"**{row['commune_name_fr']}** — priorité R1 **{_fmt(row.get('r1_priority_rank'))}/{scope_info['communes']}**.\n\n"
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


def compare(intent: Intent) -> ToolResult:
    entities = intent.entities[:2]
    if len(entities) < 2:
        return ToolResult(
            answer="Donnez deux douars ou deux communes à comparer.",
            tool_calls=["compare_entities"],
        )
    if entities[0].kind != entities[1].kind:
        return ToolResult(
            answer="Je peux comparer deux douars entre eux ou deux communes entre elles, pas un douar avec une commune.",
            tool_calls=["compare_entities"],
        )

    kind = entities[0].kind
    if kind == "commune":
        rows = [
            db.fetch_one(
                """
                select commune_code, commune_name_fr, population, douars,
                       douars_located, douars_unlocated, pct_covered_60_winter,
                       population_beyond_60_winter, mean_eari,
                       equity_intersection_douars, equity_intersection_population,
                       r1_priority_rank
                from r1_communes where commune_code = :code
                """,
                {"code": entity.code},
            )
            for entity in entities
        ]
        names = [row.get("commune_name_fr") if row else entity.name for row, entity in zip(rows, entities)]
        blocks = [
            f"**Comparaison R1 — {names[0]} vs {names[1]}**\n",
            f"- **Population** : {_row_value(rows[0], 'population', _fmt)} vs {_row_value(rows[1], 'population', _fmt)}",
            f"- **Douars** : {_row_value(rows[0], 'douars', _fmt)} vs {_row_value(rows[1], 'douars', _fmt)}",
            f"- **Douars non localisés** : {_row_value(rows[0], 'douars_unlocated', _fmt)} vs {_row_value(rows[1], 'douars_unlocated', _fmt)}",
            f"- **Couverture 60 min** : {_row_value(rows[0], 'pct_covered_60_winter', _pct)} vs {_row_value(rows[1], 'pct_covered_60_winter', _pct)}",
            f"- **Personnes au-delà de 60 min** : {_row_value(rows[0], 'population_beyond_60_winter', _fmt)} vs {_row_value(rows[1], 'population_beyond_60_winter', _fmt)}",
            f"- **EARI moyen** : {_row_value(rows[0], 'mean_eari', lambda v: _fmt(v, 1))} vs {_row_value(rows[1], 'mean_eari', lambda v: _fmt(v, 1))}",
            f"- **Priorité R1** : {_row_value(rows[0], 'r1_priority_rank', _fmt)} vs {_row_value(rows[1], 'r1_priority_rank', _fmt)}",
            f"- **Groupe d'équité (douars)** : {_row_value(rows[0], 'equity_intersection_douars', _fmt)} vs {_row_value(rows[1], 'equity_intersection_douars', _fmt)}",
            f"- **Groupe d'équité (personnes)** : {_row_value(rows[0], 'equity_intersection_population', _fmt)} vs {_row_value(rows[1], 'equity_intersection_population', _fmt)}",
        ]
        valid = [(row, entity) for row, entity in zip(rows, entities) if row and row.get("mean_eari") is not None]
        if valid:
            winner, winner_entity = max(valid, key=lambda item: float(item[0]["mean_eari"]))
            blocks.append(
                f"\n**Plus isolée** : {winner_entity.name} (EARI moyen {_fmt(winner.get('mean_eari'), 1)})."
            )
        blocks.append("\nLes douars non localisés sont exclus des temps ; les communes hors pilote ne sont pas disponibles.")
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
                select douar_code, douar_name_ar, commune_code, commune_name_fr,
                       population, eari, eari_rank, time_health_winter_min,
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
            f"- **Population** : {_row_value(rows[0], 'population', _fmt)} vs {_row_value(rows[1], 'population', _fmt)}",
            f"- **EARI** : {_row_value(rows[0], 'eari', lambda v: _fmt(v, 1))} vs {_row_value(rows[1], 'eari', lambda v: _fmt(v, 1))}",
            f"- **Rang EARI** : {_row_value(rows[0], 'eari_rank', _fmt)} vs {_row_value(rows[1], 'eari_rank', _fmt)}",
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


def ranking(intent: Intent) -> ToolResult:
    metric = intent.params.get("metric", "eari")
    n = intent.params.get("top_n", 5)
    confidence = intent.params.get("confidence", "located")
    text_norm = normalize(intent.raw)
    entity, outside_res = _resolve_r1_entity(intent.entity, text_norm)
    if outside_res is not None:
        return outside_res

    if intent.params.get("scope") == "commune_ranking" or (
        entity is None and "commune" in intent.raw.lower()
    ):
        order_col = _require_identifier(
            "r1_priority_rank" if "prioritaire" in intent.raw.lower() else "mean_eari",
            _ALLOWED_COMMUNE_ORDER_COLS,
            "commune order column",
        )
        # r1_priority_rank=1 is highest priority (ASC); mean_eari highest is most isolated (DESC).
        order_dir = "asc" if order_col == "r1_priority_rank" else "desc"
        rows = db.fetch_all(
            f"""
            select commune_code, commune_name_fr, r1_priority_rank, population,
                   population_beyond_60_winter, pct_covered_60_winter, mean_eari,
                   equity_intersection_douars, equity_intersection_population
            from r1_communes
            order by {order_col} {order_dir} nulls last
            limit :n
            """,
            {"n": n},
        )
        lines = "\n".join(
            f"{i}. **{r['commune_name_fr']}** — EARI moyen {_fmt(r.get('mean_eari'), 1)}, "
            f"{_fmt(r.get('population_beyond_60_winter'))} personnes au-delà de 60 min, "
            f"couverture {_pct(r.get('pct_covered_60_winter'))}"
            for i, r in enumerate(rows, 1)
        )
        ranking_label = "priorité R1" if order_col == "r1_priority_rank" else "EARI moyen"
        return ToolResult(
            answer=f"Top {len(rows)} communes par {ranking_label} :\n\n{lines}",
            facts={"ranking": "communes", "order_col": order_col, "rows": rows},
            sources=[{"type": "postgis", "name": "r1_communes"}],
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
    elif entity is not None and entity.kind == "douar":
        where.append("douar_code = :douar_code")
        params["douar_code"] = entity.code
    rows = db.fetch_all(
        f"""
        select douar_code, douar_name_ar, commune_code, commune_name_fr, population,
               eari, eari_rank, time_health_winter_min,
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
        line = (
            f"{i}. **{row.get('douar_name_ar') or row['douar_code']}** "
            f"({row.get('commune_name_fr')}) — "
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
            f"{' à ' + entity.name if entity and entity.kind == 'commune' else ''} :\n\n{text_lines}\n\n"
            "Les douars non localisés sont exclus de ce classement."
        ),
        facts={"ranking": metric, "rows": rows},
        sources=[{"type": "postgis", "name": "r1_villages"}],
        tool_calls=["ranking_douars"],
        map_focus=_points_map(rows),
    )


def _resolve_r1_entity(
    entity: Entity | None, text_norm: str
) -> tuple[Entity | None, ToolResult | None]:
    """Normalize commune entities for r1_villages / pilot tools.

    'Chefchaouen' in tth_communes is the urban municipality (outside the 27-commune
    rural pilot), while users routinely say 'Chefchaouen' or 'pilote de Chefchaouen'
    to refer to the pilot province itself. Non-pilot communes outside Chefchaouen
    return an explicit outside-pilot message instead of misleading zeros.
    """
    if entity is None or entity.kind != "commune" or entity.pilot:
        return entity, None
    if entity._name_norm == "chefchaouen" and "commune" not in text_norm.split():
        return None, None
    scope_info = knowledge.get_scope()
    return None, ToolResult(
        answer=(
            f"**{entity.name}**"
            + (f" ({entity.province})" if entity.province and entity.province != entity.name else "")
            + f" ne fait pas partie des **{scope_info['communes']} communes du pilote** Stage 05 "
            "(Chefchaouen rural). Je ne peux donc pas calculer ces indicateurs R1 pour cette commune."
        ),
        facts={"commune_code": entity.code, "outside_pilot": True},
        sources=[{"type": "postgis", "name": "tth_communes", "filter": f"commune_code={entity.code}"}],
        tool_calls=["outside_pilot_guard"],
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
                    f"dans `facilities_tth` (sur {_fmt(row.get('chefchaouen'))} dans la province de "
                    f"Chefchaouen et {_fmt(row.get('total'))} dans la région TTH)."
                ),
                facts={**row, "facility_type": facility_type, "commune_code": raw_entity.code},
                sources=[{"type": "postgis", "name": "facilities_tth",
                          "filter": f"type={facility_type},commune_code={raw_entity.code}"}],
                tool_calls=["count_facilities"],
            )
        row = db.fetch_one(
            """
            select count(*) as total,
                   count(*) filter (where province = 'Chefchaouen') as chefchaouen,
                   count(*) filter (where commune_code in (select commune_code from r1_communes)) as pilot
            from facilities_tth where type = :type
            """,
            {"type": facility_type},
        ) or {}
        return ToolResult(
            answer=(
                f"La base TTH contient **{_fmt(row.get('total'))} {label}** : "
                f"**{_fmt(row.get('chefchaouen'))}** dans la province de Chefchaouen et "
                f"**{_fmt(row.get('pilot'))}** dans les {scope_info['communes']} communes du pilote. "
                "La source est `facilities_tth` ; le pilote ne couvre que Chefchaouen."
            ),
            facts={**row, "facility_type": facility_type},
            sources=[{"type": "postgis", "name": "facilities_tth", "filter": f"type={facility_type}"}],
            tool_calls=["count_facilities"],
        )

    entity, outside_res = _resolve_r1_entity(raw_entity, text_norm)
    if outside_res is not None:
        return outside_res

    wants_tth_region = (
        raw_entity is None
        and "pilote" not in text_norm
        and any(w in text_norm for w in ("region tth", "toute la region", "tanger tetouan al hoceima", "tth"))
    )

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
        if wants_tth_region:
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
                    f"dans `tth_communes` (dont **{_fmt(row.get('rural'))} rurales** et "
                    f"**{_fmt(row.get('urban'))} urbaines** ; le pilote Stage 05 couvre "
                    f"**{scope_info['communes']} communes** de Chefchaouen)."
                ),
                facts={**row, "scope": "tth"},
                sources=[{"type": "postgis", "name": "tth_communes"}],
                tool_calls=["count_communes"],
            )
        n = scope_info["communes"]
        return ToolResult(
            answer=f"Le pilote compte **{n} communes**.",
            facts={"communes": n},
            sources=[{"type": "postgis", "name": "r1_communes"}],
            tool_calls=["count_communes"],
        )
    if "douar" in text and ("combien" in text or "how many" in text) and not any(
        w in text for w in ("personne", "habitant", "population", "temps", "min",
                            "people", "inhabitants", "beyond", "minutes", "coverage")
    ):
        if wants_tth_region:
            scope_info = knowledge.get_scope()
            row = db.fetch_one(
                """
                select count(*) as douars,
                       count(*) filter (where lat is not null) as located,
                       count(*) filter (where lat is null) as unlocated,
                       sum(population) as population,
                       sum(population) filter (where lat is null) as unlocated_population
                from douars_geolocated
                """
            ) or {}
            if wants_unlocated:
                answer = (
                    f"La région TTH compte **{_fmt(row.get('unlocated'))} douars non localisés** "
                    f"dans `douars_geolocated` ({_fmt(row.get('unlocated_population'))} habitants, "
                    f"sur **{_fmt(row.get('douars'))}** douars au total)."
                )
            elif wants_located:
                answer = (
                    f"La région TTH compte **{_fmt(row.get('located'))} douars localisés** "
                    f"dans `douars_geolocated` (sur **{_fmt(row.get('douars'))}** au total)."
                )
            else:
                answer = (
                    f"La région Tanger-Tétouan-Al Hoceima compte **{_fmt(row.get('douars'))} douars** "
                    f"dans `douars_geolocated` (**{_fmt(row.get('located'))} localisés**, "
                    f"**{_fmt(row.get('unlocated'))} non localisés** ; le pilote Chefchaouen en couvre "
                    f"**{scope_info['douars']}**)."
                )
            return ToolResult(
                answer=answer,
                facts={**row, "scope": "tth"},
                sources=[{"type": "postgis", "name": "douars_geolocated"}],
                tool_calls=["count_douars"],
            )
        if (entity and entity.kind == "commune") or wants_unlocated or wants_located:
            where = ["1=1"]
            params: dict[str, Any] = {}
            if entity and entity.kind == "commune":
                where.append("commune_code = :commune_code")
                params["commune_code"] = entity.code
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
            scope = f" à **{entity.name}**" if entity and entity.kind == "commune" else " dans le pilote"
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
                answer = (
                    f"**{entity.name}** compte **{_fmt(row.get('douars'))} douars**, dont "
                    f"**{_fmt(row.get('located'))} localisés** et "
                    f"**{_fmt(row.get('unlocated'))} non localisés**."
                )
            return ToolResult(
                answer=answer,
                facts=row,
                sources=[{"type": "postgis", "name": "r1_villages"}],
                tool_calls=["count_douars"],
            )
        scope_info = knowledge.get_scope()
        return ToolResult(
            answer=(
                f"Le pilote compte **{scope_info['douars']} douars**, dont "
                f"**{scope_info['located']} localisés** et "
                f"**{scope_info['unlocated']} non localisés**."
            ),
            facts=scope_info,
            sources=[{"type": "postgis", "name": "r1_villages"}],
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
        elif entity is not None and entity.kind == "douar":
            where.append("douar_code = :douar_code")
            params["douar_code"] = entity.code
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
        scope = f" à {entity.name}" if entity and entity.kind == "commune" else ""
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
            facts={**row, "population_only": True,
                   "population_filter": "unlocated" if wants_unlocated else ("located" if wants_located else "all")},
            sources=[{"type": "postgis", "name": "r1_villages"}],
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
    elif entity is not None and entity.kind == "douar":
        where.append("douar_code = :douar_code")
        params["douar_code"] = entity.code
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
            answer=f"Répartition par confiance pour le seuil {threshold} min :\n\n{lines}",
            facts={"groups": rows, "threshold": threshold, "service": service},
            sources=[{"type": "postgis", "name": "r1_villages"}],
            tool_calls=["aggregate_by_confidence"],
        )

    row = db.fetch_one(
        f"""
        select count(*) as n, sum(population) as population,
               sum(population) filter (where {time_col} <= :threshold) as covered,
               sum(population) filter (where {time_col} > :threshold) as beyond,
               count(*) filter (where {time_col} is null) as missing_n,
               sum(population) filter (where {time_col} is null) as missing_pop
        from r1_villages where {' and '.join(where)}
        """,
        params,
    ) or {}
    located_pop = float(row.get("covered") or 0) + float(row.get("beyond") or 0)
    pct_covered = (100 * float(row.get("covered") or 0) / located_pop) if located_pop else None
    label = SERVICE_LABELS[service]
    scope = f" à {entity.name}" if entity and entity.kind == "commune" else ""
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
        facts={**row, "threshold": threshold, "service": service, "coverage_pct": pct_covered},
        sources=[{"type": "postgis", "name": "r1_villages", "filter": f"threshold={threshold}"}],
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

    params = {"budget": budget, "threshold": threshold}
    if objective and not compare:
        rows = db.fetch_all(
            f"select * from {plan_table} where budget_mad=:budget and threshold_min=:threshold and objective=:objective",
            {**params, "objective": objective},
        )
    else:
        rows = db.fetch_all(
            f"select * from {plan_table} where budget_mad=:budget and threshold_min=:threshold order by objective",
            params,
        )
    if not rows:
        return ToolResult(
            answer="Je ne trouve pas de plan pour ce budget et ce seuil.",
            facts=params, tool_calls=["scenario_lookup"],
        )
    plan_ids = [r["plan_id"] for r in rows]
    sites = db.fetch_all(
        f"select * from {site_table} where plan_id = any(:plans) order by plan_id, site_id",
        {"plans": plan_ids},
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
            f"{reached}, dont **{_fmt(row.get(cfg['vulnerable']))} vulnérables**, "
            f"coût {_mad(row.get(cfg['cost']))}/{unit[:-1] if unit.endswith('s') else unit}."
        )
        st = sites_by_plan.get(row["plan_id"], [])
        if st:
            site_bits = [
                f"{site['site_id']} ({site.get('commune_name_fr') or '—'}, "
                f"{site.get('constraint_status') or 'inconnu'})"
                for site in st
            ]
            line += f" Sites : {', '.join(site_bits)}."
        lines.append(line)
    label = "santé" if service == "health" else "écoles"
    adjustment_note = (
        f"_Note : {'; '.join(adjustments)}._\n\n" if adjustments else ""
    )
    answer = (
        f"**Plans {label} — {_mad(budget)} / {threshold} min**"
        f"{' (comparaison des trois objectifs)' if compare else ''} :\n\n"
        + adjustment_note
        + "\n".join(lines)
        + "\n\nCe sont des options sous un scénario, pas une recommandation de construction. "
        "Les coûts sont des hypothèses de capital (personnel, foncier et capacité non inclus)."
    )
    map_focus = _points_map([s for st in sites_by_plan.values() for s in st])
    facts_out: dict[str, Any] = {"plans": rows, "sites": sites}
    if adjustments:
        facts_out["adjusted_from"] = {
            "budget": requested_budget,
            "threshold": requested_threshold,
        }
    return ToolResult(
        answer=answer,
        facts=facts_out,
        sources=[{"type": "postgis", "name": cfg["plans"], "filter": f"budget={budget},threshold={threshold}"}],
        tool_calls=["scenario_lookup"],
        map_focus=map_focus,
    )


def metrics(intent: Intent) -> ToolResult:
    s = knowledge.metrics_summary()
    scope = s.get("scope", {})
    lines = [
        "**M1 — accès villageois (pilote)** : substitut SIG, validation spatiale par commune. "
        f"MAE {_min(s.get('m1_mae'))}, R² {_fmt(s.get('m1_r2'), 2)}, "
        f"couverture de l'intervalle 80 % {_pct(100 * s.get('m1_coverage_80')) if s.get('m1_coverage_80') is not None else 'non disponible'}.",
    ]
    if s.get("m1_regional_mae") is not None:
        reg_cov = (
            _pct(100 * s["m1_regional_coverage_80"])
            if s.get("m1_regional_coverage_80") is not None
            else "non disponible"
        )
        lines.append(
            f"**M1 régional (TTH, hors pilote)** : MAE {_min(s.get('m1_regional_mae'))}, "
            f"R² {_fmt(s.get('m1_regional_r2'), 3)}, couverture 80 % {reg_cov} "
            f"({_fmt(s.get('m1_regional_located'))} localisés sur {_fmt(s.get('m1_regional_rows'))} douars — "
            "repérage uniquement, classement intra-régional faible)."
        )
    m2_line = (
        "**M2 — sites** : modèle de présence, pas une optimalité. "
        f"Santé : AUC {_fmt(s.get('m2_auc'), 3)}, AP {_fmt(s.get('m2_ap'), 3)}"
    )
    if s.get("school_auc") is not None:
        m2_line += f" ; écoles : AUC {_fmt(s.get('school_auc'), 3)}, AP {_fmt(s.get('school_ap'), 3)}"
    m2_line += "."
    lines.append(m2_line)
    lines.extend([
        f"**R1/EARI** : écart d'isolement {_fmt(s.get('r1_gap_all_pp'), 1)} pp (tous) et "
        f"{_fmt(s.get('r1_gap_high_pp'), 1)} pp (haute confiance) ; "
        f"EARI moyen {_fmt(s.get('eari', {}).get('mean') if isinstance(s.get('eari'), dict) else None, 1)}.",
        f"**Périmètre** : {scope.get('douars')} douars, {scope.get('located')} localisés, "
        f"{scope.get('unlocated')} non localisés ({_fmt(scope.get('unlocated_population'))} habitants).",
    ])
    sources = [
        {"type": "model", "name": "m1_village_access"},
        {"type": "model", "name": "m2_site_suitability"},
        {"type": "file", "name": "output/handoff/manifest.json"},
    ]
    if s.get("m1_regional_mae") is not None:
        sources.append({"type": "model", "name": "m1_village_access/regional_metrics.json"})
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
    sites = db.fetch_all(
        """
        select plan_id, site_id, commune_name_fr, constraint_status,
               in_protected_area_osm, in_forest_osm, flood_zone_100yr_jrc,
               flood_zone_500yr_jrc, dist_river_m
        from r2_sites order by plan_id, site_id
        """
    )
    statuses = {}
    for s in sites:
        statuses[s.get("constraint_status") or "inconnu"] = statuses.get(s.get("constraint_status") or "inconnu", 0) + 1
    line = ", ".join(f"{k} : {v}" for k, v in sorted(statuses.items()))
    protected = sum(1 for s in sites if s.get("in_protected_area_osm"))
    flood = sum(1 for s in sites if s.get("flood_zone_100yr_jrc"))
    return ToolResult(
        answer=(
            f"Les sites R2 portent un `constraint_status`. Sur les {len(sites)} sélections de plans : "
            f"**{line}**. D-027 exclut par défaut les aires protégées et la zone inondable "
            f"100 ans ; ici {protected} site(s) protégé(s) et {flood} site(s) en zone 100 ans "
            "sont présents dans les tables de sites (à vérifier dans le plan concerné). "
            "La forêt, la rivière à 100 m et la zone 500 ans sont des drapeaux, pas des exclusions."
        ),
        facts={"constraints": statuses, "sites": len(sites)},
        sources=[{"type": "postgis", "name": "r2_sites"}],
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
