#!/usr/bin/env python3
"""Build the visual index-comparison report in datathon-docs.

Reads the Stage 15 outputs and writes a self-contained HTML file with embedded
charts and maps.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "output" / "tables"
MAPS = ROOT / "output" / "maps"
DOCS = ROOT.parent / "datathon-docs"
ASSETS = Path("/tmp/opencode/index_report")
REPORT = DOCS / "index-comparison-report.html"

NAVY = "#0B1F33"
TEAL = "#0F766E"
ORANGE = "#EA580C"
AMBER = "#F59E0B"
SLATE = "#64748B"
RED = "#DC2626"
GREEN = "#059669"
PURPLE = "#7C3AED"
BG = "#F1F5F9"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.15,
    "grid.color": SLATE,
    "axes.edgecolor": "#CBD5E1",
    "axes.labelcolor": NAVY,
    "xtick.color": SLATE,
    "ytick.color": SLATE,
    "text.color": NAVY,
})


def save(fig, name: str) -> Path:
    path = ASSETS / name
    fig.savefig(path, dpi=155, bbox_inches="tight")
    plt.close(fig)
    return path


def img_tag(path: Path, alt: str, caption: str = "") -> str:
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    cap = f"<figcaption>{caption}</figcaption>" if caption else ""
    return f'<figure><img src="data:image/png;base64,{data}" alt="{html.escape(alt)}">{cap}</figure>'


def fmt_int(value) -> str:
    try:
        return f"{int(round(float(value))):,}"
    except Exception:
        return str(value)


def dist_chart(df: pd.DataFrame) -> Path:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
    bins = np.arange(0, 101, 5)
    for ax, col, title, color in (
        (axes[0], "old_score", "Old isolation score", ORANGE),
        (axes[1], "eari", "EARI", TEAL),
    ):
        ax.hist(df[col], bins=bins, color=color, alpha=0.85, edgecolor="white")
        median = df[col].median()
        mean = df[col].mean()
        ax.axvline(median, color=NAVY, linestyle="--", linewidth=1.2)
        ax.axvline(mean, color=SLATE, linestyle=":", linewidth=1.2)
        ax.set_title(title, fontsize=12, weight="bold", loc="left")
        ax.set_xlabel("Score (0–100)")
        ax.set_xlim(0, 100)
        ax.text(
            0.98, 0.95,
            f"median {median:.1f}\nmean {mean:.1f}",
            transform=ax.transAxes, ha="right", va="top", fontsize=9, color=SLATE,
        )
    axes[0].set_ylabel("Douars")
    fig.suptitle("Both indices are zero-inflated: most villages are within the thresholds",
                 fontsize=13, weight="bold", x=0.01, ha="left")
    fig.tight_layout()
    return save(fig, "distributions.png")


def scatter_chart(df: pd.DataFrame, summary: dict) -> Path:
    fig, ax = plt.subplots(figsize=(7.5, 6.5))
    colors = {"high": TEAL, "medium": AMBER, "unlocated": RED}
    for conf, color in colors.items():
        sub = df[df["confidence"] == conf]
        ax.scatter(
            sub["pct_old"], sub["pct_eari"], s=22, alpha=0.72,
            color=color, edgecolor="white", linewidth=0.2,
            label=f"{conf} confidence (n={len(sub)})",
        )
    ax.plot([0, 100], [0, 100], color=SLATE, linestyle="--", linewidth=1)
    ax.axvline(80, color=SLATE, linestyle=":", linewidth=1)
    ax.axhline(80, color=SLATE, linestyle=":", linewidth=1)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Old score — percentile rank")
    ax.set_ylabel("EARI — percentile rank")
    ax.set_title("The new index refines the ranking; it does not overturn it",
                 fontsize=13, weight="bold", loc="left")
    ax.text(
        0.03, 0.97,
        f"Spearman {summary['comparison']['spearman']:.3f}\n"
        f"top-20% overlap {summary['comparison']['top20pct_overlap']}/{int(round(0.2 * len(df)))}\n"
        f"top-20 list overlap {summary['comparison']['top20_overlap']}/20",
        transform=ax.transAxes, va="top", fontsize=9.5,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white", edgecolor="#E2E8F0"),
    )
    ax.legend(loc="lower right", fontsize=8.5, frameon=True)
    fig.tight_layout()
    return save(fig, "scatter.png")


def heatmap_chart(df: pd.DataFrame) -> Path:
    cols = ["old_score", "access_deficit", "seasonal_penalty", "capacity_gap", "need", "eari"]
    labels = ["Old", "Access", "Seasonal", "Capacity", "Need", "EARI"]
    corr = df[cols].corr(method="spearman")
    fig, ax = plt.subplots(figsize=(6.5, 5.4))
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=35, ha="right")
    ax.set_yticklabels(labels)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center",
                    fontsize=9, color="white" if abs(corr.iloc[i, j]) > 0.55 else NAVY)
    ax.set_title("Spearman correlation — components are correlated, not independent",
                 fontsize=12, weight="bold", loc="left")
    fig.colorbar(im, ax=ax, shrink=0.75, label="Spearman ρ")
    fig.tight_layout()
    return save(fig, "heatmap.png")


def dumbbell_chart(changes: pd.DataFrame, df: pd.DataFrame) -> Path:
    changes = changes.merge(
        df[["douar_code", "pct_old", "pct_eari"]], on="douar_code", how="left"
    ).sort_values("pct_eari")
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    y = np.arange(len(changes))
    for i, row in enumerate(changes.itertuples()):
        color = TEAL if "Entered" in row.direction else ORANGE
        ax.plot([row.pct_old, row.pct_eari], [i, i], color=color, linewidth=2.2, alpha=0.65)
        ax.scatter(row.pct_old, i, color="white", edgecolor=color, s=55, zorder=3)
        ax.scatter(row.pct_eari, i, color=color, s=55, zorder=3)
    ax.axvline(80, color=SLATE, linestyle=":", linewidth=1)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r.commune_fr} · {r.douar_code[-4:]}" for r in changes.itertuples()])
    ax.set_xlabel("Percentile rank (higher = more isolated)")
    ax.set_title("Top-20% changes: seasonality and capacity move a few villages",
                 fontsize=13, weight="bold", loc="left")
    ax.text(0.99, 0.02, "○ old  ● EARI", transform=ax.transAxes, ha="right", fontsize=9, color=SLATE)
    fig.tight_layout()
    return save(fig, "dumbbell.png")


def bundle_chart(df: pd.DataFrame) -> Path:
    counts = df["service_bundle"].value_counts().sort_index()
    pop = df.groupby("service_bundle")["population"].sum().reindex(counts.index)
    colors = ["#B91C1C", "#DC2626", "#F59E0B", "#84CC16", "#059669", "#047857"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    axes[0].bar(counts.index, counts.values, color=colors[:len(counts)], edgecolor="white")
    axes[0].set_title("Douars by service bundle", fontsize=12, weight="bold", loc="left")
    axes[0].set_xlabel("Services within threshold (of 5)")
    axes[0].set_ylabel("Douars")
    for x, v in zip(counts.index, counts.values):
        axes[0].text(x, v + 3, f"{v}", ha="center", fontsize=9, color=NAVY)
    axes[1].bar(pop.index, pop.values, color=colors[:len(pop)], edgecolor="white")
    axes[1].set_title("Population by service bundle", fontsize=12, weight="bold", loc="left")
    axes[1].set_xlabel("Services within threshold (of 5)")
    axes[1].set_ylabel("People")
    for x, v in zip(pop.index, pop.values):
        axes[1].text(x, v + 2000, f"{int(v/1000)}k", ha="center", fontsize=9, color=NAVY)
    fig.suptitle("Service bundle: 214 douars / 85,097 people reach at most 2 of 5 services",
                 fontsize=13, weight="bold", x=0.01, ha="left")
    fig.tight_layout()
    return save(fig, "bundle.png")


def seasonal_chart(df: pd.DataFrame) -> Path:
    values = df["seasonal_gap_min"].clip(upper=80)
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.hist(values, bins=np.arange(0, 85, 5), color=ORANGE, alpha=0.85, edgecolor="white")
    median = df["seasonal_gap_min"].median()
    p90 = df["seasonal_gap_min"].quantile(0.9)
    ax.axvline(median, color=NAVY, linestyle="--", linewidth=1.2, label=f"median {median:.1f} min")
    ax.axvline(p90, color=RED, linestyle=":", linewidth=1.2, label=f"P90 {p90:.1f} min")
    ax.set_xlabel("Winter − summer health-centre time (min, clipped at 80)")
    ax.set_ylabel("Douars")
    ax.set_title("Seasonal penalty: 8.2% of douars face a >30 min winter gap",
                 fontsize=12, weight="bold", loc="left")
    ax.legend(frameon=True)
    fig.tight_layout()
    return save(fig, "seasonal.png")


def abi_chart(df: pd.DataFrame) -> Path:
    g = df.groupby("commune_fr")[["abi_school", "abi_health"]].sum()
    g["total"] = g.sum(axis=1)
    g = g.sort_values("total", ascending=True).tail(10)
    fig, ax = plt.subplots(figsize=(9.5, 5.0))
    y = np.arange(len(g))
    ax.barh(y, g["abi_school"] / 1e3, color=TEAL, label="School trips", height=0.68)
    ax.barh(y, g["abi_health"] / 1e3, left=g["abi_school"] / 1e3, color=ORANGE,
            label="Health / hospital trips", height=0.68)
    ax.set_yticks(y)
    ax.set_yticklabels(g.index)
    ax.set_xlabel("Thousand person-hours per year")
    ax.set_title("Access burden — top 10 communes by annual person-hours lost",
                 fontsize=12, weight="bold", loc="left")
    ax.legend(frameon=True, loc="lower right")
    fig.tight_layout()
    return save(fig, "abi.png")


def equity_chart(equity: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4.0))
    names = equity["group"].tolist()
    vals = equity["baseline_60min_pct"].tolist()
    colors = [ORANGE, TEAL, PURPLE]
    bars = ax.barh(names, vals, color=colors, height=0.55)
    for bar, row in zip(bars, equity.itertuples()):
        ax.text(bar.get_width() + 1.5, bar.get_y() + bar.get_height() / 2,
                f"{bar.get_width():.1f}% covered · {row.n} douars · {row.population:,} people",
                va="center", fontsize=9, color=NAVY)
    ax.set_xlim(0, 110)
    ax.set_xlabel("Baseline 60-min coverage (%)")
    ax.set_title("The old equity group is mostly already covered",
                 fontsize=12, weight="bold", loc="left")
    fig.tight_layout()
    return save(fig, "equity.png")


def r2_chart(r2: pd.DataFrame) -> Path:
    groups = r2["equity_group"].unique().tolist()
    plans = ["efficient", "balanced", "equity_first"]
    labels = {"efficient": "Efficient", "balanced": "Balanced", "equity_first": "Equity-first"}
    colors = {"efficient": SLATE, "balanced": AMBER, "equity_first": TEAL}
    fig, ax = plt.subplots(figsize=(10, 4.4))
    x = np.arange(len(groups))
    width = 0.26
    for k, plan in enumerate(plans):
        vals = [
            r2[(r2["equity_group"] == group) & (r2["plan"] == plan)]["group_newly_covered"].iloc[0]
            for group in groups
        ]
        bars = ax.bar(x + (k - 1) * width, vals, width, color=colors[plan], label=labels[plan])
        for bar, val in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 80,
                    f"{int(val):,}", ha="center", fontsize=8.5, color=NAVY)
    ax.set_xticks(x)
    ax.set_xticklabels(["Q5 (old)", "EARI top 20%", "Q5 ∩ EARI"], fontsize=9)
    ax.set_ylabel("Group members newly covered")
    ax.set_title("8M / 60 min: the old Q5 keeps the trade-off; EARI alone removes it",
                 fontsize=12, weight="bold", loc="left")
    ax.legend(frameon=True)
    fig.tight_layout()
    return save(fig, "r2_equity.png")


def confidence_chart(df: pd.DataFrame) -> Path:
    order = [c for c in ("high", "medium", "unlocated") if c in set(df["confidence"])]
    g = df.groupby("confidence")[["old_score", "eari"]].mean().reindex(order)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    x = np.arange(len(order))
    ax.bar(x - 0.18, g["old_score"], 0.36, color=ORANGE, label="Old")
    ax.bar(x + 0.18, g["eari"], 0.36, color=TEAL, label="EARI")
    ax.set_xticks(x)
    ax.set_xticklabels([o.title() for o in order])
    ax.set_ylabel("Mean score")
    ax.set_title("Both indices are higher on medium-confidence geolocations",
                 fontsize=12, weight="bold", loc="left")
    ax.legend(frameon=True)
    fig.tight_layout()
    return save(fig, "confidence.png")


def html_table(df: pd.DataFrame, columns: list[tuple[str, str]], *, classes: str = "") -> str:
    head = "".join(f"<th>{html.escape(label)}</th>" for _, label in columns)
    rows = []
    for row in df.itertuples(index=False):
        cells = []
        for key, _ in columns:
            value = getattr(row, key)
            if isinstance(value, float):
                if np.isnan(value):
                    text = "—"
                elif abs(value) >= 1000:
                    text = f"{value:,.0f}"
                else:
                    text = f"{value:,.2f}".rstrip("0").rstrip(".")
            else:
                text = html.escape(str(value))
            cells.append(f"<td>{text}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table class="{classes}"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(TABLES / "index_spike_douars.csv", dtype={"douar_code": str, "commune_code": str})
    equity = pd.read_csv(TABLES / "index_equity_groups.csv")
    r2 = pd.read_csv(TABLES / "index_r2_equity_comparison.csv")
    changes = pd.read_csv(TABLES / "index_top20_changes.csv", dtype={"douar_code": str})
    summary = json.loads((TABLES / "index_spike_summary.json").read_text(encoding="utf-8"))

    charts = {
        "dist": dist_chart(df),
        "scatter": scatter_chart(df, summary),
        "heatmap": heatmap_chart(df),
        "dumbbell": dumbbell_chart(changes, df),
        "bundle": bundle_chart(df),
        "seasonal": seasonal_chart(df),
        "abi": abi_chart(df),
        "equity": equity_chart(equity),
        "r2": r2_chart(r2),
        "confidence": confidence_chart(df),
    }
    maps = {
        "old": MAPS / "index_old.png",
        "eari": MAPS / "index_eari.png",
        "diff": MAPS / "index_difference.png",
        "bundle": MAPS / "index_service_bundle.png",
        "equity": MAPS / "index_equity_groups.png",
    }

    old = summary["old"]
    eari = summary["eari"]
    comp = summary["comparison"]
    bundle = summary["service_bundle"]
    seasonal = summary["seasonal"]
    abi = summary["abi"]
    q5 = next(g for g in summary["equity_groups"] if g["group"].startswith("Vulnerability Q5"))
    eari20 = next(g for g in summary["equity_groups"] if g["group"] == "EARI top 20%")
    inter = next(g for g in summary["equity_groups"] if "∩" in g["group"])
    at_most_two = sum(bundle[str(i)]["douars"] for i in range(3))
    at_most_two_pop = sum(bundle[str(i)]["population"] for i in range(3))

    equity = equity.copy()
    equity["group"] = equity["group"].str.replace("(current)", "(old)", regex=False)
    equity_table = html_table(
        equity,
        [
            ("group", "Group"),
            ("n", "Douars"),
            ("population", "Population"),
            ("baseline_60min_pct", "60-min baseline"),
            ("mean_old", "Mean old"),
            ("mean_eari", "Mean EARI"),
            ("mean_vulnerability", "Mean vulnerability"),
            ("population_beyond_60min", "People beyond 60 min"),
        ],
    )
    changes_table = html_table(
        changes,
        [
            ("direction", "Direction"),
            ("commune_fr", "Commune"),
            ("douar_code", "Douar"),
            ("old_score", "Old"),
            ("eari", "EARI"),
            ("seasonal_gap_min", "Winter gap"),
            ("service_bundle", "Bundle"),
        ],
    )
    r2 = r2.copy()
    r2["equity_group"] = r2["equity_group"].str.replace("(current)", "(old)", regex=False)
    r2_table = html_table(
        r2,
        [
            ("equity_group", "Equity group"),
            ("plan", "Plan"),
            ("coverage_gain_pp", "Gain (pp)"),
            ("people_reached", "People reached"),
            ("group_newly_covered", "Group newly covered"),
            ("selected_communes", "Sites"),
        ],
    )

    body = f"""
    <header class="hero">
      <div class="eyebrow">RifAccess · Chefchaouen pilot · 2026-11-25</div>
      <h1>Isolation Index 2.0</h1>
      <p class="lede">The old R1 score vs the new Effective Access &amp; Resilience Index —
      what changes, what does not, and what it means for the R2 decision layer.</p>
      <div class="hero-meta">
        <span>{summary['n_douars_located']} located douars (of {summary['n_douars_total']})</span><span>27 communes</span><span>{summary['population_located']:,} people</span>
        <span class="badge">desk-validated</span><span class="badge">adopted 2026-11-25</span>
      </div>
      <div class="kpis">
        <div class="kpi"><span class="kpi-value">{comp['spearman']:.3f}</span><span class="kpi-label">Spearman old vs EARI</span></div>
        <div class="kpi"><span class="kpi-value">{comp['top20pct_overlap']}/159</span><span class="kpi-label">top-20% overlap</span></div>
        <div class="kpi"><span class="kpi-value">{at_most_two}</span><span class="kpi-label">douars with ≤2/5 services</span></div>
        <div class="kpi"><span class="kpi-value">{abi['total_person_hours_per_year']/1e6:.1f}M</span><span class="kpi-label">person-hours/year lost</span></div>
        <div class="kpi"><span class="kpi-value">{inter['n']}</span><span class="kpi-label">sharply targeted equity douars</span></div>
      </div>
    </header>

    <main>
      <section>
        <h2>1. Why we are changing the index</h2>
        <div class="grid2">
          <div>
            <p>The old R1 score is a solid, time-based isolation measure: it combines
            service-time deficits with vulnerability. It already avoids the main trap
            of distance-only indices. But it ignores three things that matter in the Rif:</p>
            <ul>
              <li><b>Seasonality</b> — winter can be much worse than summer.</li>
              <li><b>Capacity</b> — a nearby but overcrowded facility is not accessible.</li>
              <li><b>Breadth</b> — a village can be 0/5 services, not just far from one.</li>
            </ul>
            <p>Another team is adding household electricity and water to its index.
            We deliberately do <b>not</b> do that: those are amenities and development
            outcomes, not access. Mixing them makes the score harder to interpret and
            rewards the wrong intervention. We measure <b>access</b>; amenities are a
            separate profile.</p>
          </div>
          <div class="callout">
            <div class="callout-title">Our position</div>
            <p><b>They measure what a village has. We measure what it costs to reach what it needs.</b></p>
            <p>Electricity and water matter, but a village with electricity and no road is
            still isolated. When facility-level readiness data exists, we use it to adjust
            <i>capacity</i>, not to score household amenities.</p>
          </div>
        </div>
      </section>

      <section>
        <h2>2. The old index</h2>
        <div class="formula">
          <code>d(i,s) = clip((T(i,s) − τ(s)) / τ(s), 0, 1)</code><br>
          <code>Old(i) = 100 × ( Σ_s w(s)·d(i,s) ) × (1 + β·v(i)) / (1 + β)</code>
        </div>
        <p class="muted">Five services: road 30 · primary 30 · collège 60 · health 60 · hospital 120 min.
        Weights 0.15 / 0.15 / 0.15 / 0.30 / 0.25. β = 0.5; v = vulnerability percentile.</p>
        <div class="grid2">
          {img_tag(charts['dist'], 'Old and new score distributions', 'Both indices are zero-inflated; the new one shifts the tail slightly upward.')}
          {img_tag(maps['old'], 'Old isolation map', 'Old R1 score. Red = more isolated.')}
        </div>
        <div class="stat-row">
          <div><b>{old['mean']:.1f}</b><span>mean</span></div>
          <div><b>{old['median']:.1f}</b><span>median</span></div>
          <div><b>{old['p90']:.1f}</b><span>P90</span></div>
          <div><b>{old['flag_60_n']}</b><span>score ≥60</span></div>
          <div><b>{old['flag_60_population']:,}</b><span>people in flagged douars</span></div>
        </div>
      </section>

      <section>
        <h2>3. The new index: EARI</h2>
        <div class="formula">
          <code>access_core = clip(access_deficit + 0.20·seasonal_penalty + 0.10·capacity_gap, 0, 1)</code><br>
          <code>EARI(i) = 100 × access_core × (1 + β·v(i)) / (1 + β)</code>
        </div>
        <div class="grid4">
          <div class="component"><span class="component-value">1.00</span><b>Access deficit</b><p>Same five-service weighted deficit as the old index; the base.</p></div>
          <div class="component"><span class="component-value">+0.20</span><b>Seasonal penalty</b><p>Health winter − summer gap, normalised by 60 min.</p></div>
          <div class="component"><span class="component-value">+0.10</span><b>Capacity penalty</b><p>Relative E2SFCA capacity gap (proxy-based).</p></div>
          <div class="component"><span class="component-value">×β</span><b>Need amplifier</b><p>Vulnerability amplifies isolation; it cannot create it.</p></div>
        </div>
        <div class="callout">
          <div class="callout-title">Design choice</div>
          <p>Access deficit is the base. Seasonality and capacity are <b>additive penalties</b>;
          vulnerability is an <b>amplifier</b>. A village with zero access deficit remains at zero,
          even if it is vulnerable. That keeps the index an isolation measure, not a need score.</p>
        </div>
        <div class="grid2">
          {img_tag(maps['eari'], 'EARI map', 'EARI. The broad geography is similar; the tail gains seasonal and capacity penalties.')}
          {img_tag(charts['heatmap'], 'Component correlations', 'The components are correlated; the index is not adding five independent signals.')}
        </div>
        <div class="stat-row">
          <div><b>{eari['mean']:.1f}</b><span>mean</span></div>
          <div><b>{eari['median']:.1f}</b><span>median</span></div>
          <div><b>{eari['p90']:.1f}</b><span>P90</span></div>
          <div><b>{eari['flag_60_n']}</b><span>score ≥60</span></div>
          <div><b>{eari['top20_threshold']:.1f}</b><span>top-20% threshold</span></div>
        </div>
      </section>

      <section>
        <h2>4. Old vs new — what actually changes</h2>
        <div class="grid2">
          {img_tag(charts['scatter'], 'Old vs new percentile scatter', 'Percentile ranks. The diagonal is “no change”; points above it are ranked more isolated by EARI.')}
          {img_tag(charts['dumbbell'], 'Top-20% changes', 'Six villages cross the top-20% boundary; the broad top-20% set overlaps 156/159.')}
        </div>
        <div class="grid2">
          {img_tag(maps['diff'], 'Rank-change map', 'Percentile change. Red = EARI ranks more isolated; blue = less isolated.')}
          <div>
            <h3>What the comparison says</h3>
            <ul>
              <li><b>Broad ranking is stable:</b> Spearman {comp['spearman']:.3f}; top-20% overlap {comp['top20pct_overlap']}/159; top-50 list {comp['top50_overlap']}/50.</li>
              <li><b>The top-20 list is sensitive:</b> only {comp['top20_overlap']}/20 of the individual top-20 douars are the same. Scores near the threshold are close.</li>
              <li><b>New entrants</b> are seasonal/capacity cases: Tizgane, Bni Selmane, Bni Ahmed Cherqia; leavers include Talambote and Tanaqoub.</li>
              <li><b>This is a refinement, not a revolution.</b> The old index is already a good access measure; EARI adds reliability and transparency.</li>
            </ul>
            <p class="muted">The new index should be used for prioritisation and communication. It should not replace the old score for historical comparisons without a clear break.</p>
          </div>
        </div>
        <h3>Villages that cross the top-20% boundary</h3>
        {changes_table}
      </section>

      <section>
        <h2>5. The additions that matter most</h2>
        <div class="grid2">
          {img_tag(charts['bundle'], 'Service bundle', f'{at_most_two} douars / {at_most_two_pop:,} people reach at most 2 of 5 services.')}
          {img_tag(maps['bundle'], 'Service bundle map', '0–5 essential services within the policy thresholds.')}
        </div>
        <div class="grid2">
          {img_tag(charts['seasonal'], 'Seasonal penalty', f"Median winter gap {seasonal['median_gap_min']:.1f} min; P90 {seasonal['p90_gap_min']:.1f} min; {seasonal['share_gt_30min_pct']:.1f}% above 30 min.")}
          {img_tag(charts['abi'], 'Access burden', f"{abi['total_person_hours_per_year']:,} person-hours/year; {abi['per_capita_person_hours']:.1f} per capita. School trips dominate ({abi['school_share_pct']:.1f}%).")}
        </div>
        <div class="callout warn">
          <div class="callout-title">Read the ABI as an illustration, not a measurement</div>
          <p>ABI uses trip-frequency assumptions: 180 school days, 2 health trips, 1 hospital trip per year.
          It is powerful for communication and prioritisation, but it is not observed travel behaviour.
          The service-bundle count and the EARI components are the defensible core.</p>
        </div>
      </section>

      <section>
        <h2>6. The equity question — the most important result</h2>
        <p>The old R2 equity group was the top <b>vulnerability</b> quintile; it was mostly
        already covered: <b>{q5['baseline_60min_pct']:.1f}%</b> within 60 min. EARI top 20% is the
        opposite: only <b>{eari20['baseline_60min_pct']:.1f}%</b> covered. The adopted group is the
        intersection: <b>{inter['n']} douars</b>, <b>{inter['population']:,} people</b>,
        <b>{inter['baseline_60min_pct']:.1f}%</b> covered.</p>
        <div class="grid2">
          {img_tag(charts['equity'], 'Equity group baseline coverage', 'The current vulnerability group is mostly covered; the access-based groups are not.')}
          {img_tag(maps['equity'], 'Equity group map', f'Both = high vulnerability AND high EARI ({inter["n"]} douars); EARI only; vulnerability only.')}
        </div>
        {equity_table}
        <h3>What this does to R2 (8M / 60 min)</h3>
        {img_tag(charts['r2'], 'R2 equity comparison', 'Group members newly covered by each plan. EARI alone removes the trade-off; the intersection preserves it with a much sharper group.')}
        {r2_table}
        <div class="callout">
          <div class="callout-title">Adopted</div>
          <p>Use <b>vulnerability ∩ EARI</b> as the equity group for R2. It preserves the
          efficiency–equity trade-off but focuses it on a small, genuinely double-disadvantaged
          group. EARI top 20% alone is a good <b>place-based isolation</b> ranking, but a poor
          equity constraint: because it is defined by access, the efficient plan already covers it.</p>
        </div>
      </section>

      <section>
        <h2>7. Verdict</h2>
        <div class="grid2">
          <div>
            <h3>What changes</h3>
            <ul>
              <li>Ranking gains seasonality and capacity; a few top villages move.</li>
              <li>Service bundle and ABI make the story communicable.</li>
              <li>Equity targeting becomes much sharper with the intersection group.</li>
              <li>R2 can keep the same plan while making a much stronger equity claim.</li>
            </ul>
          </div>
          <div>
            <h3>What does not change</h3>
            <ul>
              <li>The broad geography of isolation.</li>
              <li>The old score remains valid for historical comparison.</li>
              <li>EARI does not include electricity/water; that is deliberate.</li>
              <li>Coordinates remain options under a scenario, not fixed answers.</li>
            </ul>
          </div>
        </div>
        <div class="scorecard">
          <div><span>Old index</span><b>Strong baseline</b><small>time + vulnerability; stable, interpretable</small></div>
          <div><span>EARI</span><b>Better prioritisation</b><small>season + capacity + need amplifier; same geography</small></div>
          <div><span>Equity</span><b>Adopted: intersection</b><small>vulnerability ∩ EARI; {inter['n']} douars, {inter['population']:,} people</small></div>
          <div><span>Next</span><b>Adopted; dashboard next</b><small>EARI is in the R1 handoff; the R2 equity group is vulnerability ∩ EARI</small></div>
        </div>
      </section>

      <section>
        <h2>8. Method and caveats</h2>
        <div class="grid2">
          <div>
            <h3>Method</h3>
            <ul>
              <li>{summary['n_douars_located']} located Chefchaouen douars (of {summary['n_douars_total']}); {summary['douars_unlocated']} unlocated douars ({summary['population_unlocated']:,} people) are excluded from index values and kept blank in the handoff.</li>
              <li>Old score recomputed from the five service times; max difference {summary['old_recomputed_max_abs_diff']:.3f}.</li>
              <li>EARI weights: access 1.00 base, seasonal +0.20, capacity +0.10, vulnerability amplifier β = 0.5.</li>
              <li>Capacity gap is a <b>relative percentile</b> of E2SFCA health winter; E2SFCA uses type-based supply proxies.</li>
              <li>ABI frequencies: school 180 days, health 2 trips, hospital 1 trip per year [ASSUMPTION].</li>
            </ul>
          </div>
          <div>
            <h3>Caveats</h3>
            <ul>
              <li>This is a pilot; medium-confidence geolocation remains a limitation.</li>
              <li>Capacity and seasonality are proxies, not observed staffing or road closures.</li>
              <li>Any composite has weight choices; EARI is shown with components so the choice is visible.</li>
              <li>ABI is illustrative; do not present it as measured travel behaviour.</li>
              <li>Electricity/water are intentionally excluded from the access composite; they belong in a separate development profile.</li>
            </ul>
          </div>
        </div>
        <p class="muted">Generated from <code>pipelines/15_index_spike.py</code>. Full tables:
        <code>output/tables/index_spike_*.csv</code>. Maps: <code>output/maps/index_*.png</code>.
        EARI is now in the R1 handoff and the R2 equity group; this report is the
        evaluation evidence behind that decision.</p>
      </section>
    </main>
    <footer>RifAccess · Chefchaouen pilot · desk-validated · schema and code in the Datathon repository</footer>
    """

    css = """
    :root{--navy:#0B1F33;--teal:#0F766E;--orange:#EA580C;--bg:#F1F5F9;--card:#fff;--muted:#64748B;--border:#E2E8F0}
    *{box-sizing:border-box}
    body{margin:0;background:var(--bg);color:var(--navy);font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;line-height:1.55}
    .hero{background:linear-gradient(135deg,#0B1F33 0%,#0F3D4A 60%,#115E59 100%);color:#fff;padding:54px 7vw 42px}
    .eyebrow{font-size:.78rem;letter-spacing:.14em;text-transform:uppercase;color:#99F6E4;font-weight:700}
    .hero h1{font-size:clamp(2.2rem,5vw,4rem);line-height:1.05;margin:.35rem 0 .6rem;letter-spacing:-.03em}
    .lede{max-width:780px;font-size:1.08rem;color:#D1FAE5;margin:0 0 1.2rem}
    .hero-meta{display:flex;gap:14px;flex-wrap:wrap;font-size:.85rem;color:#A7F3D0;margin-bottom:1.4rem}
    .badge{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.22);padding:2px 10px;border-radius:999px}
    .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
    .kpi{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14);border-radius:14px;padding:14px 16px}
    .kpi-value{display:block;font-size:1.5rem;font-weight:800;letter-spacing:-.02em}
    .kpi-label{display:block;font-size:.76rem;color:#A7F3D0;margin-top:2px}
    main{max-width:1180px;margin:0 auto;padding:28px 22px 60px}
    section{background:var(--card);border:1px solid var(--border);border-radius:20px;padding:26px 28px;margin:20px 0;box-shadow:0 8px 30px rgba(15,23,42,.04)}
    h2{font-size:1.5rem;letter-spacing:-.02em;margin:0 0 12px}
    h3{font-size:1.02rem;margin:18px 0 8px}
    p{margin:0 0 12px}
    ul{margin:8px 0 12px;padding-left:20px}
    li{margin:5px 0}
    .muted{color:var(--muted);font-size:.9rem}
    .grid2{display:grid;grid-template-columns:1fr 1fr;gap:22px;align-items:start}
    .grid4{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:14px 0}
    .component{background:#F8FAFC;border:1px solid var(--border);border-radius:14px;padding:14px}
    .component-value{display:block;font-size:1.3rem;font-weight:800;color:var(--teal)}
    .component b{display:block;margin:2px 0 4px}
    .component p{font-size:.82rem;color:var(--muted);margin:0}
    figure{margin:0}
    figure img{width:100%;border-radius:12px;border:1px solid var(--border);display:block}
    figcaption{font-size:.8rem;color:var(--muted);margin-top:6px}
    .formula{background:#0B1F33;color:#E2E8F0;border-radius:14px;padding:16px 18px;margin:8px 0 14px;font-size:.88rem;overflow:auto}
    .formula code{color:#99F6E4;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
    .callout{background:#ECFDF5;border-left:4px solid var(--teal);border-radius:0 12px 12px 0;padding:14px 18px;margin:12px 0}
    .callout.warn{background:#FFF7ED;border-left-color:var(--orange)}
    .callout-title{font-weight:800;font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--teal);margin-bottom:4px}
    .callout.warn .callout-title{color:var(--orange)}
    .stat-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-top:14px}
    .stat-row div{background:#F8FAFC;border:1px solid var(--border);border-radius:12px;padding:10px 12px}
    .stat-row b{display:block;font-size:1.2rem}
    .stat-row span{display:block;font-size:.75rem;color:var(--muted)}
    table{width:100%;border-collapse:collapse;font-size:.82rem;margin:10px 0 16px}
    th{text-align:left;background:#F8FAFC;color:var(--muted);font-weight:700;padding:9px 8px;border-bottom:1px solid var(--border);white-space:nowrap}
    td{padding:8px;border-bottom:1px solid #F1F5F9;vertical-align:top}
    tr:hover td{background:#F8FAFC}
    .scorecard{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:14px}
    .scorecard div{background:#0B1F33;color:#fff;border-radius:14px;padding:14px}
    .scorecard span{display:block;font-size:.72rem;color:#99F6E4;text-transform:uppercase;letter-spacing:.1em}
    .scorecard b{display:block;font-size:1.02rem;margin:3px 0}
    .scorecard small{color:#CBD5E1;font-size:.78rem;line-height:1.35;display:block}
    footer{text-align:center;color:var(--muted);font-size:.78rem;padding:0 20px 40px}
    @media(max-width:860px){.grid2{grid-template-columns:1fr}section{padding:20px}.hero{padding:38px 22px 30px}}
    @media print{body{background:#fff}.hero{background:#0B1F33}section{box-shadow:none;break-inside:avoid}}
    """

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RifAccess — Isolation Index 2.0</title>
<style>{css}</style>
</head>
<body>
{body}
</body>
</html>
"""
    REPORT.write_text(page, encoding="utf-8")
    print(f"wrote {REPORT} ({REPORT.stat().st_size/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
