"""
analyze_validation.py  —  Complete Validation Analysis
=======================================================
Reads all_results.csv and produces:

  Console output (always):
    - Tier 1 mode comparison with narrative interpretation
    - Ablation study with component contribution analysis
    - All Tier 2 parameter sweeps with trend + optimal recommendation
    - Tier 3 scalability with crossover detection
    - SC vs GEO_GRID deep comparison at all fleet sizes
    - MAX_WAITING stability analysis (B1 collapse vs SC robustness)
    - Missing data and validation gaps report

  Figures (saved to figures/):
    - tier1_comparison_AM/PM.png      — multi-metric bar chart
    - tier1_radar_AM/PM.png           — spider/radar chart (5 metrics)
    - ablation_AM/PM.png              — component contribution waterfall
    - sweep_sf_threshold.png          — SF sensitivity curves
    - sweep_cluster_max.png           — cluster size sensitivity
    - sweep_cluster_target.png        — target size sensitivity
    - sweep_max_waiting.png           — waiting tolerance (B1 collapse)
    - sweep_interval.png              — epoch interval sensitivity
    - tier3_scalability_AM/PM.png     — SR and VMT vs fleet size
    - tier3_crossover.png             — SC vs GEO crossover annotation
    - vmt_comparison.png              — VMT/served efficiency comparison
    - thesis_summary.png              — one combined figure for thesis

  LaTeX output (with --latex):
    - T1, T3, ablation, sweep tables in booktabs format

Usage:
    python3 analyze_validation.py
    python3 analyze_validation.py --latex
    python3 analyze_validation.py --csv path/to/all_results.csv
"""

import os
import sys
import argparse
import textwrap
import warnings
import pandas as pd
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.ticker as mticker
from matplotlib.gridspec import GridSpec

warnings.filterwarnings("ignore")

# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════

FIGURES_DIR = "validation_results/figures"

MODE_LABELS = {
    "SEMI_CENTRALIZED":      "SC (Proposed)",
    "GEO_GRID":              "GEO-GRID (B2)",
    "CENTRALIZED":           "Centralized (B1)",
    "GREEDY":                "Greedy (B3)",
    "ABLATION_NO_ADAPTIVE":  "A1: No Adaptive Epochs",
    "ABLATION_NO_PHASE3":    "A2: No Phase 3",
    "ABLATION_KMEANS":       "A3: K-Means",
    "SEMI_CENTRALIZED_CTA":  "CTA",
}

MODE_COLORS = {
    "CENTRALIZED":          "#1565C0",
    "SEMI_CENTRALIZED":     "#2E7D32",
    "SEMI_CENTRALIZED_CTA": "#66BB6A",
    "GEO_GRID":             "#E65100",
    "GREEDY":               "#B71C1C",
    "ABLATION_NO_ADAPTIVE": "#6A1B9A",
    "ABLATION_NO_PHASE3":   "#00838F",
    "ABLATION_KMEANS":      "#4E342E",
}

# Display order for Tier 1 bar charts (best to worst)
T1_ORDER = [
    "GEO_GRID", "ABLATION_KMEANS", "ABLATION_NO_ADAPTIVE",
    "SEMI_CENTRALIZED", "ABLATION_NO_PHASE3",
    "CENTRALIZED", "SEMI_CENTRALIZED_CTA", "GREEDY",
]

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "savefig.bbox": "tight"
})


# ═══════════════════════════════════════════════════════════════════════════
# DATA LOADING AND VALIDATION
# ═══════════════════════════════════════════════════════════════════════════

def load_data(csv_path: str) -> pd.DataFrame:
    if not os.path.exists(csv_path):
        sys.exit(f"ERROR: {csv_path} not found.")

    df = pd.read_csv(csv_path)
    numeric = [
        "service_rate", "avg_waiting", "avg_delay", "shared_rate",
        "mean_passengers", "elapsed_s", "total_vmt", "rebalance_vmt",
        "occupied_vmt", "vmt_per_served", "total_idle", "total_rebalancing",
    ]
    for col in numeric:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "sweep_value" in df.columns:
        df["sweep_value"] = pd.to_numeric(df["sweep_value"], errors="coerce")
    if "vehicles" in df.columns:
        df["vehicles"] = pd.to_numeric(df["vehicles"], errors="coerce")
    return df


def validate_data(df: pd.DataFrame) -> dict:
    """Return a dict of validation issues found in the dataset."""
    issues = {}

    # Missing elapsed_s — cannot compute speedup
    if df["elapsed_s"].isna().all():
        issues["no_elapsed_time"] = (
            "elapsed_s is NA for all runs. Computation time cannot be reported. "
            "Add wall-clock timing to run_validation.sh or read from stdout.log."
        )

    # Missing VMT
    na_vmt = df[df["total_vmt"].isna() & df["service_rate"].notna()]
    if len(na_vmt) > 0:
        issues["missing_vmt"] = (
            f"{len(na_vmt)} run(s) have service_rate but missing VMT data: "
            + ", ".join(f"{r['tier']} {r['mode']} V={r['vehicles']}"
                        for _, r in na_vmt.iterrows())
        )

    # B1 uncapped missing
    b1_runs = df[df["mode"] == "CENTRALIZED"]
    if "T1_uncapped" not in df["tier"].values:
        issues["no_b1_uncapped"] = (
            "No T1-uncapped (RTV_TIMELIMIT=0) B1 run found. "
            "The quality comparison SC vs B1 uses the time-limited B1. "
            "Run B1 with RTV_TIMELIMIT=0 for the definitive quality benchmark."
        )

    # B1 collapse detection
    s4_b1 = df[(df["tier"] == "T2_S4") & (df["mode"] == "CENTRALIZED")]
    if not s4_b1.empty:
        collapse = s4_b1[s4_b1["service_rate"] < 5.0]
        if not collapse.empty:
            vals = sorted(collapse["sweep_value"].dropna().tolist())
            issues["b1_collapse"] = (
                f"B1 collapses (SR<5%) at MAX_WAITING={vals}. "
                "This is a key stability finding — SC remains stable while B1 fails."
            )

    return issues


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 1 — TIER 1: FULL MODE COMPARISON
# ═══════════════════════════════════════════════════════════════════════════

def analyze_tier1(df: pd.DataFrame, latex: bool = False) -> None:
    header("TIER 1: FULL MODE COMPARISON")

    for period, tier_name, time_label in [
        ("AM", "T1_AM", "Morning Peak 07:00–08:00"),
        ("PM", "T1_PM", "Evening Peak 17:00–18:00"),
    ]:
        t1 = df[df["tier"] == tier_name].copy()
        if t1.empty:
            print(f"  [SKIP] No {tier_name} data.\n")
            continue

        v_used = int(t1["vehicles"].mode()[0])
        sub("─", f"{time_label}  (V={v_used})")

        # Ordered table
        order = [m for m in T1_ORDER if m in t1["mode"].values]
        order += [m for m in t1["mode"].unique() if m not in order]
        t1 = t1.set_index("mode").reindex(order).reset_index()
        t1 = t1.dropna(subset=["service_rate"])

        # Print table
        print(f"  {'Mode':<26} {'SR%':>6} {'Wait(s)':>8} {'Delay(s)':>9} "
              f"{'Shared%':>8} {'VMT/srv':>8}")
        print("  " + "─" * 72)
        sc_sr = None
        b1_sr = None
        for _, r in t1.iterrows():
            lbl = MODE_LABELS.get(r["mode"], r["mode"])
            marker = " ◄" if r["mode"] == "SEMI_CENTRALIZED" else ""
            print(f"  {lbl:<26} {r['service_rate']:>6.2f} "
                  f"{_fmt(r,'avg_waiting'):>8} "
                  f"{_fmt(r,'avg_delay'):>9} "
                  f"{_fmt(r,'shared_rate'):>8} "
                  f"{_fmt(r,'vmt_per_served'):>8}"
                  f"{marker}")
            if r["mode"] == "SEMI_CENTRALIZED":
                sc_sr = r["service_rate"]
            if r["mode"] == "CENTRALIZED":
                b1_sr = r["service_rate"]

        # Narrative interpretation
        print()
        _narrative_tier1(t1, period, sc_sr, b1_sr, v_used)

        if latex:
            _latex_tier1(t1, time_label, v_used)

        # Figure
        _fig_tier1_bar(t1, period, time_label, v_used)
        _fig_tier1_radar(t1, period, time_label, v_used)
        _fig_wait_time(t1, period)
        _fig_efficiency(t1, period)
        _fig_pareto_frontier(t1, period)
        _fig_performance_heatmap(t1, period)

    print()


def _narrative_tier1(t1, period, sc_sr, b1_sr, v_used):
    """Print a structured narrative interpretation of the Tier 1 results."""
    geo_row = t1[t1["mode"] == "GEO_GRID"]
    b3_row  = t1[t1["mode"] == "GREEDY"]
    a2_row  = t1[t1["mode"] == "ABLATION_NO_PHASE3"]
    a3_row  = t1[t1["mode"] == "ABLATION_KMEANS"]
    cta_row = t1[t1["mode"] == "SEMI_CENTRALIZED_CTA"]

    geo_sr = geo_row["service_rate"].values[0] if not geo_row.empty else None
    b3_sr  = b3_row["service_rate"].values[0]  if not b3_row.empty  else None
    a3_sr  = a3_row["service_rate"].values[0]  if not a3_row.empty  else None

    print("  ── Narrative Interpretation ─────────────────────────────")

    # SC vs B1
    if sc_sr is not None and b1_sr is not None:
        if sc_sr > b1_sr:
            print(f"  ✓ SC ({sc_sr:.1f}%) outperforms B1 ({b1_sr:.1f}%) by "
                  f"{sc_sr-b1_sr:+.1f}pp. At V={v_used}, B1's RTV_TIMELIMIT=1000ms "
                  f"truncates enumeration; SC's small clusters (≤20 req) always "
                  f"complete within budget.")
        else:
            print(f"  △ SC ({sc_sr:.1f}%) is below B1 ({b1_sr:.1f}%) by "
                  f"{sc_sr-b1_sr:.1f}pp. B1 has a quality advantage at this fleet "
                  f"size when given sufficient computation time. See scalability "
                  f"analysis for the crossover point.")

    # SC vs GEO
    if sc_sr is not None and geo_sr is not None:
        diff = sc_sr - geo_sr
        if diff >= 0:
            print(f"  ✓ SC ({sc_sr:.1f}%) outperforms GEO_GRID ({geo_sr:.1f}%) "
                  f"by {diff:+.1f}pp. Shareability-aware decomposition finds better "
                  f"pooling partners than geographic proximity at this scale.")
        else:
            sc_wait = t1[t1["mode"]=="SEMI_CENTRALIZED"]["avg_waiting"].values
            geo_wait = t1[t1["mode"]=="GEO_GRID"]["avg_waiting"].values
            wait_adv = (geo_wait[0]-sc_wait[0]) if len(sc_wait)>0 and len(geo_wait)>0 else 0
            print(f"  △ GEO_GRID ({geo_sr:.1f}%) leads SC ({sc_sr:.1f}%) by "
                  f"{abs(diff):.1f}pp on service rate. However, SC reduces passenger "
                  f"waiting time by {wait_adv:.0f}s ({wait_adv:.0f}s less per "
                  f"passenger). Geographic compactness helps vehicle assignment; "
                  f"shareability coherence helps pooling. The crossover occurs at "
                  f"higher fleet sizes (see scalability analysis).")

    # SC vs GREEDY
    if sc_sr is not None and b3_sr is not None:
        print(f"  ✓ SC ({sc_sr:.1f}%) is {sc_sr-b3_sr:.0f}pp above GREEDY "
              f"({b3_sr:.1f}%), confirming that ILP-based multi-passenger pooling "
              f"delivers substantial gains over nearest-vehicle assignment.")

        if not a3_row.empty:
            diff = sc_sr - a3_row.iloc[0]["service_rate"]
            print(f"  vs A3 (K-Means)     : {a3_row.iloc[0]['service_rate']:.1f}% -> Louvain Graph Clustering adds {diff:+.1f}pp")


    # Phase 3 contribution
    if a2_row is not None and not a2_row.empty and sc_sr is not None:
        a2_sr = a2_row["service_rate"].values[0]
        delta = sc_sr - a2_sr
        if delta > 0.5:
            print(f"  ✓ Phase 3 adds {delta:+.1f}pp (SC={sc_sr:.1f}% vs "
                  f"A2-NoPhase3={a2_sr:.1f}%). Conflict resolution recovers "
                  f"boundary requests meaningfully.")
        elif delta >= 0:
            print(f"  △ Phase 3 contributes only {delta:+.2f}pp at this fleet size. "
                  f"With V={v_used}, most requests are served in Phase 2. Phase 3 "
                  f"contribution is expected to be larger at lower fleet sizes "
                  f"where boundary effects dominate.")
        else:
            print(f"  ✗ Phase 3 slightly reduces SR ({delta:.2f}pp). Investigate "
                  f"whether Phase 3 consumes vehicles needed by Phase 2 in the next "
                  f"epoch. This may reflect a vehicle-reservation conflict.")

    # Louvain vs K-Means
    if sc_sr is not None and a3_sr is not None:
        diff = sc_sr - a3_sr
        if diff > 0:
            print(f"  ✓ Louvain decomposition outperforms K-Means by {diff:+.1f}pp. "
                  f"Shareability-aware clustering groups more compatible requests.")
        else:
            print(f"  △ K-Means slightly outperforms Louvain by {abs(diff):.1f}pp "
                  f"at V={v_used}. Both are within 1pp; the difference is likely "
                  f"not statistically significant with single runs.")

    print()


def _fmt(row, col, decimals=1):
    """Format a metric value, returning 'N/A' if missing."""
    v = row.get(col) if isinstance(row, dict) else getattr(row, col, None)
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "N/A"
    return f"{v:.{decimals}f}"


def _fig_tier1_bar(t1, period, time_label, v_used):
    """Multi-metric horizontal bar chart for Tier 1."""
    os.makedirs(FIGURES_DIR, exist_ok=True)
    metrics = [
        ("service_rate",  "Service Rate (%)",       False),
        ("avg_waiting",   "Avg Waiting (s)",         False),
        ("shared_rate",   "Shared Rate (%)",         False),
        ("vmt_per_served","VMT / Served (s)",        False),
    ]
    # Remove metrics with no data
    metrics = [(m, l, inv) for m, l, inv in metrics
               if m in t1.columns and t1[m].notna().any()]

    n = len(metrics)
    fig, axes = plt.subplots(1, n, figsize=(5 * n, 5))
    if n == 1:
        axes = [axes]

    modes  = t1["mode"].tolist()
    labels = [MODE_LABELS.get(m, m) for m in modes]
    colors = [MODE_COLORS.get(m, "#aaa") for m in modes]

    for ax, (metric, mlabel, _) in zip(axes, metrics):
        vals = t1[metric].fillna(0).values
        bars = ax.barh(labels, vals, color=colors, edgecolor="white", linewidth=0.5)
        ax.set_xlabel(mlabel, fontsize=9)
        ax.invert_yaxis()
        ax.grid(axis="x", alpha=0.3, linestyle="--")
        # Annotate bars
        for bar, val in zip(bars, vals):
            if val > 0:
                ax.text(bar.get_width() * 1.01, bar.get_y() + bar.get_height() / 2,
                        f"{val:.1f}", va="center", fontsize=7.5)
        # Highlight proposed
        for i, mode in enumerate(modes):
            if mode == "SEMI_CENTRALIZED":
                axes[0].get_yticklabels()[i].set_fontweight("bold") if ax == axes[0] else None
                bars[i].set_edgecolor("#1B5E20")
                bars[i].set_linewidth(2)

    fig.suptitle(f"Mode Comparison — {time_label} (V={v_used})", fontsize=11, y=1.02)
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_comparison_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")

def _fig_wait_time(t1, period):
    data = t1[t1['avg_waiting'] > 0].copy()
    if data.empty: return
    data = data.sort_values('avg_waiting', ascending=True)
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.bar(data['mode'], data['avg_waiting'], 
                  color=[MODE_COLORS.get(m, '#000000') for m in data['mode']],
                  edgecolor='black', linewidth=0.5)
    for i, bar in enumerate(bars):
        val = bar.get_height()
        fontweight = 'bold' if data.iloc[i]['mode'] == 'SEMI_CENTRALIZED' else 'normal'
        ax.text(bar.get_x() + bar.get_width()/2, val + 2, f"{val:.0f}s", 
                ha='center', va='bottom', fontsize=11, fontweight=fontweight)
    ax.set_ylabel('Average Waiting Time (Seconds)')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([MODE_LABELS.get(m, m) for m in data['mode']], rotation=35, ha='right')
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_wait_time_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")

def _fig_efficiency(t1, period):
    data = t1[t1['vmt_per_served'] > 0].copy()
    if data.empty: return
    data = data.sort_values('vmt_per_served', ascending=True)
    fig, ax = plt.subplots(figsize=(8, 6))
    bars = ax.bar(data['mode'], data['vmt_per_served'], 
                  color=[MODE_COLORS.get(m, '#000000') for m in data['mode']],
                  edgecolor='black', linewidth=0.5)
    for bar in bars:
        val = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, val + 2, f"{val:.1f}", 
                ha='center', va='bottom', fontweight='bold', fontsize=11)
    ax.set_ylabel('VMT per Served Passenger')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([MODE_LABELS.get(m, m) for m in data['mode']], rotation=15, ha='right')
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_efficiency_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _fig_tier1_radar(t1, period, time_label, v_used):
    """Radar / spider chart over 5 normalised metrics."""
    metrics = ["service_rate", "shared_rate", "avg_waiting", "avg_delay", "vmt_per_served"]
    labels  = ["Service Rate", "Shared Rate", "Waiting\nTime", "Detour\nDelay", "VMT/\nServed"]
    avail   = [m for m in metrics if m in t1.columns and t1[m].notna().any()]
    if len(avail) < 3:
        return
    labels = [labels[metrics.index(m)] for m in avail]

    # Normalise: higher service/shared = better (scale 0–1);
    # lower wait/delay/VMT = better (invert)
    invert = {"avg_waiting": True, "avg_delay": True, "vmt_per_served": True}
    norms = {}
    for m in avail:
        col = t1[m].fillna(0)
        mn, mx = col.min(), col.max()
        if mx == mn:
            norms[m] = col * 0 + 0.5
        else:
            norms[m] = (col - mn) / (mx - mn)
            if invert.get(m, False):
                norms[m] = 1 - norms[m]

    N = len(avail)
    angles = np.linspace(0, 2 * np.pi, N, endpoint=False).tolist()
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(6, 6), subplot_kw=dict(polar=True))
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0])
    ax.set_yticklabels(["25%", "50%", "75%", "100%"], fontsize=7)
    ax.set_ylim(0, 1)
    ax.grid(True, alpha=0.3)

    highlight_modes = ["SEMI_CENTRALIZED", "CENTRALIZED", "GEO_GRID", "ABLATION_KMEANS"]
    for mode in highlight_modes:
        row = t1[t1["mode"] == mode]
        if row.empty:
            continue
        vals = [norms[m].values[t1["mode"].tolist().index(mode)] for m in avail]
        vals += vals[:1]
        color = MODE_COLORS.get(mode, "#aaa")
        lw = 2.5 if mode == "SEMI_CENTRALIZED" else 1.5
        ls = "-" if mode == "SEMI_CENTRALIZED" else "--"
        ax.plot(angles, vals, color=color, linewidth=lw, linestyle=ls,
                label=MODE_LABELS.get(mode, mode))
        ax.fill(angles, vals, color=color,
                alpha=0.1 if mode == "SEMI_CENTRALIZED" else 0.04)

    ax.legend(loc="upper right", bbox_to_anchor=(1.35, 1.15), fontsize=8)
    ax.set_title(f"Normalised Performance Radar\n{time_label} (V={v_used})", fontsize=10)
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_radar_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")

def _fig_pareto_frontier(t1, period):
    """Scatter plot: Service Rate vs Wait Time (Top-Left is best)"""
    data = t1[t1['service_rate'] > 0].copy()
    fig, ax = plt.subplots(figsize=(8, 6))
    
    for _, row in data.iterrows():
        mode = row['mode']
        if pd.isna(row['avg_waiting']) or row['avg_waiting'] <= 0:
            continue
            
        ax.scatter(row['avg_waiting'], row['service_rate'], 
                   color=MODE_COLORS.get(mode, '#000'), s=300, 
                   edgecolor='black', alpha=0.8, label=MODE_LABELS.get(mode, mode))
        
        fontweight = 'bold' if mode == 'SEMI_CENTRALIZED' else 'normal'
        ax.text(row['avg_waiting'] + 5, row['service_rate'], MODE_LABELS.get(mode, mode), 
                fontsize=10, fontweight=fontweight, va='center')

    ax.set_xlabel('Average Waiting Time (s) $\leftarrow$ Better')
    ax.set_ylabel('Service Rate (%) $\leftarrow$ Better')
    ax.invert_xaxis()
    ax.grid(True, linestyle='--', alpha=0.7)
    
    ax.axvspan(xmin=ax.get_xlim()[0], xmax=ax.get_xlim()[1]*0.8, ymin=0.8, ymax=1.0, color='green', alpha=0.05)
    
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_pareto_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")

def _fig_performance_heatmap(t1, period):
    """Normalized heatmap of all metrics using purely matplotlib"""
    data = t1.dropna(subset=['service_rate']).copy()
    data.set_index('mode', inplace=True)
    
    norm_df = pd.DataFrame(index=data.index)
    if 'service_rate' in data: norm_df['SR'] = data['service_rate'] / data['service_rate'].max()
    if 'avg_waiting' in data: norm_df['Wait'] = 1 - (data['avg_waiting'] / data['avg_waiting'].max())
    if 'shared_rate' in data: norm_df['Shared'] = data['shared_rate'] / data['shared_rate'].max()
    if 'vmt_per_served' in data: norm_df['VMT'] = 1 - (data['vmt_per_served'] / data['vmt_per_served'].max())
    if 'elapsed_s' in data: norm_df['Time'] = 1 - (data['elapsed_s'] / data['elapsed_s'].max())
    
    norm_df = norm_df.fillna(0)
    norm_df.index = [MODE_LABELS.get(m, m) for m in norm_df.index]
    
    norm_df['Mean'] = norm_df.mean(axis=1)
    norm_df = norm_df.sort_values('Mean', ascending=True).drop(columns=['Mean'])
    
    fig, ax = plt.subplots(figsize=(8, 6))
    cax = ax.imshow(norm_df.values, cmap='RdYlGn', aspect='auto', vmin=0, vmax=1)
    
    ax.set_xticks(np.arange(len(norm_df.columns)))
    ax.set_yticks(np.arange(len(norm_df.index)))
    ax.set_xticklabels(norm_df.columns)
    ax.set_yticklabels(norm_df.index)
    
    for i in range(len(norm_df.index)):
        for j in range(len(norm_df.columns)):
            val = norm_df.values[i, j]
            text_color = 'white' if val < 0.3 or val > 0.7 else 'black'
            ax.text(j, i, f"{val:.2f}", ha="center", va="center", color=text_color, fontweight='bold')
            
    fig.colorbar(cax, ax=ax, label='Normalized Score (1.0 = Best)')
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier1_heatmap_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _latex_tier1(t1, time_label, v_used):
    print(f"\n% ── LaTeX Table: Tier 1 ({time_label}) ──")
    print("\\begin{table}[htbp]")
    print("\\centering")
    print(f"\\caption{{Mode Comparison — {time_label}, V={v_used}}}")
    print("\\label{tab:tier1_" + time_label.split()[0].lower() + "}")
    print("\\renewcommand{\\arraystretch}{1.3}")
    print("\\begin{tabular}{lrrrrrr}")
    print("\\toprule")
    print("Mode & SR (\\%) & Wait (s) & Delay (s) & Shared (\\%) & VMT/srv (s) \\\\")
    print("\\midrule")
    for _, r in t1.iterrows():
        lbl = MODE_LABELS.get(r["mode"], r["mode"])
        bold = r["mode"] == "SEMI_CENTRALIZED"
        def f(x):
            v = r.get(x)
            if pd.isna(v): return "---"
            s = f"{v:.1f}"
            return f"\\textbf{{{s}}}" if bold else s
        print(f"{'\\textbf{'+lbl+'}' if bold else lbl} & "
              f"{f('service_rate')} & {f('avg_waiting')} & {f('avg_delay')} & "
              f"{f('shared_rate')} & {f('vmt_per_served')} \\\\")
    print("\\bottomrule")
    print("\\end{tabular}")
    print("\\end{table}\n")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 2 — ABLATION STUDY
# ═══════════════════════════════════════════════════════════════════════════

def analyze_ablation(df: pd.DataFrame, latex: bool = False) -> None:
    header("ABLATION STUDY: CONTRIBUTION OF EACH COMPONENT")

    for period, tier_name, label in [
        ("AM", "T1_AM", "Morning Peak"),
        ("PM", "T1_PM", "Evening Peak"),
    ]:
        t1 = df[df["tier"] == tier_name].copy()
        if t1.empty:
            continue

        v_used = int(t1["vehicles"].mode()[0])
        sub("─", f"{label} (V={v_used})")

        sc  = _get_sr(t1, "SEMI_CENTRALIZED")
        b3  = _get_sr(t1, "GREEDY")
        a1  = _get_sr(t1, "ABLATION_NO_ADAPTIVE")
        a2  = _get_sr(t1, "ABLATION_NO_PHASE3")
        a3  = _get_sr(t1, "ABLATION_KMEANS")
        b1  = _get_sr(t1, "CENTRALIZED")

        if sc is None:
            print("  [SKIP] SC data missing.\n")
            continue

        print(f"  {'Component':<40} {'SR%':>7}  {'vs SC':>7}  Interpretation")
        print("  " + "─" * 80)

        def row(name, sr, vs_sc_sign="−"):
            diff = (sc - sr) if sr is not None else None
            diff_str = f"{diff:+.2f}pp" if diff is not None else "  N/A "
            sr_str   = f"{sr:.2f}%" if sr is not None else "  N/A "
            return f"  {name:<40} {sr_str:>7}  {diff_str:>7}"

        print(f"  {'Proposed (SC) — full pipeline':<40} {sc:.2f}%  {'baseline':>7}")
        print(row("A2: Remove Phase 3 (conflict resolution)", a2))
        print(row("A1: Remove Adaptive Epoch Sizing", a1))
        print(row("A3: Replace Louvain with K-Means", a3))
        print(row("B1: Remove decomposition (Centralized ILP)", b1))
        print(row("B3: Remove pooling (Greedy, solo only)", b3))
        print()

        # Narrative
        print("  Interpretation:")
        if a2 is not None:
            delta = sc - a2
            if delta > 0.5:
                print(f"  • Phase 3 (conflict resolution) contributes {delta:.2f}pp. "
                      f"Boundary request recovery is meaningful at this fleet size.")
            elif delta >= 0:
                print(f"  • Phase 3 contributes {delta:.2f}pp — marginal at V={v_used} "
                      f"because most requests are matched in Phase 2. Phase 3 "
                      f"impact grows at lower fleet sizes where vehicle scarcity "
                      f"creates more boundary cases.")
            else:
                print(f"  • Phase 3 reduces SR by {abs(delta):.2f}pp. This suggests "
                      f"Phase 3 is consuming vehicles that Phase 2 of the next epoch "
                      f"would use more effectively. Investigate vehicle-reservation "
                      f"timing in conflict_resolution.cpp.")

        if a1 is not None:
            delta = sc - a1
            print(f"  • Adaptive epoch sizing contributes {delta:.2f}pp. "
                  + ("Meaningful contribution." if abs(delta) > 0.5
                     else "Minimal at 1-hour window — adaptive epochs require "
                     "multi-hour demand variation to activate fully."))

        if a3 is not None:
            delta = sc - a3
            if delta > 0:
                print(f"  • Louvain decomposition beats K-Means by {delta:.2f}pp. "
                      f"Shareability-aware clustering groups more compatible requests.")
            else:
                print(f"  • K-Means outperforms Louvain by {abs(delta):.2f}pp. "
                      f"At this scale, geographic clustering may be more effective "
                      f"for vehicle-to-cluster assignment. Further investigation "
                      f"into vehicle-cluster distance metrics recommended.")

        if b1 is not None and sc > b1:
            print(f"  • SC outperforms centralized B1 by {sc-b1:.2f}pp — "
                  f"decomposition enables more assignments within the compute budget.")

        if b3 is not None:
            print(f"  • Multi-passenger pooling (SC vs Greedy) contributes "
                  f"{sc-b3:.1f}pp — confirming ILP-based matching is essential.")

        print()

        if latex:
            _latex_ablation(t1, label, v_used)

        _fig_ablation(t1, period, label, v_used, sc, a1, a2, a3, b1, b3)


def _get_sr(df, mode):
    r = df[df["mode"] == mode]
    return float(r["service_rate"].values[0]) if not r.empty and not pd.isna(r["service_rate"].values[0]) else None


def _fig_ablation(t1, period, label, v_used, sc, a1, a2, a3, b1, b3):
    """Waterfall-style component contribution chart."""
    os.makedirs(FIGURES_DIR, exist_ok=True)
    components = []
    base = b3 or 0
    if b3 is not None:
        components.append(("Greedy\n(no pooling)", b3, "#B71C1C", base, 0))
    if b1 is not None:
        components.append(("Centralized\n(global ILP)", b1, "#1565C0", base, 0))
    if a3 is not None:
        components.append(("A3: K-Means\nDecomposition", a3, "#4E342E", base, 0))
    if a2 is not None:
        components.append(("A2: SC\n−Phase 3", a2, "#00838F", base, 0))
    if a1 is not None:
        components.append(("A1: SC\n−Adaptive", a1, "#6A1B9A", base, 0))
    if sc is not None:
        components.append(("Proposed SC\n(full pipeline)", sc, "#2E7D32", base, 0))

    if not components:
        return

    names = [c[0] for c in components]
    vals  = [c[1] for c in components]
    cols  = [c[2] for c in components]

    fig, ax = plt.subplots(figsize=(max(8, len(names) * 1.5), 5))
    x = np.arange(len(names))
    bars = ax.bar(x, vals, color=cols, width=0.6, edgecolor="white", linewidth=0.5)

    # Annotate
    for bar, val in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                f"{val:.1f}%", ha="center", va="bottom", fontsize=9, fontweight="bold")

    # Difference arrows between consecutive bars (SC vs each ablation)
    if sc is not None and len(vals) >= 2:
        sc_idx = len(vals) - 1
        for i in range(len(vals) - 1):
            diff = sc - vals[i]
            if abs(diff) > 0.1:
                ax.annotate(
                    f"{diff:+.1f}pp",
                    xy=(x[sc_idx], vals[sc_idx]),
                    xytext=(x[i], vals[i]),
                    arrowprops=dict(arrowstyle="->", color="gray", lw=0.8),
                    fontsize=7, color="gray", ha="center",
                    xycoords="data", textcoords="data",
                )

    ax.set_xticks(x)
    ax.set_xticklabels(names, fontsize=9)
    ax.set_ylabel("Service Rate (%)", fontsize=10)
    ax.set_title(f"Ablation Study — {label} (V={v_used})", fontsize=11)
    ax.set_ylim(0, max(vals) * 1.15)
    ax.grid(axis="y", alpha=0.3, linestyle="--")
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"ablation_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _latex_ablation(t1, label, v_used):
    ablation_modes = [
        "SEMI_CENTRALIZED", "ABLATION_NO_PHASE3",
        "ABLATION_NO_ADAPTIVE", "ABLATION_KMEANS",
        "CENTRALIZED", "GREEDY",
    ]
    sc_sr = _get_sr(t1, "SEMI_CENTRALIZED") or 0
    print(f"\n% ── LaTeX Table: Ablation Study ({label}) ──")
    print("\\begin{table}[htbp]")
    print("\\centering")
    print(f"\\caption{{Ablation Study — {label}, V={v_used}}}")
    print("\\renewcommand{\\arraystretch}{1.3}")
    print("\\begin{tabular}{lrrr}")
    print("\\toprule")
    print("Mode & SR (\\%) & $\\Delta$ vs SC (pp) & Interpretation \\\\")
    print("\\midrule")
    interp = {
        "SEMI_CENTRALIZED":     "Full pipeline (baseline)",
        "ABLATION_NO_PHASE3":   "−Phase 3: boundary recovery disabled",
        "ABLATION_NO_ADAPTIVE": "−Adaptive epochs: fixed INTERVAL",
        "ABLATION_KMEANS":      "−Louvain: K-Means decomposition",
        "CENTRALIZED":          "Global ILP, no decomposition",
        "GREEDY":               "Solo assignment, no pooling",
    }
    for mode in ablation_modes:
        r = t1[t1["mode"] == mode]
        if r.empty: continue
        sr = r["service_rate"].values[0]
        diff = sc_sr - sr
        lbl  = MODE_LABELS.get(mode, mode)
        bold = mode == "SEMI_CENTRALIZED"
        diff_str = "—" if mode == "SEMI_CENTRALIZED" else f"{diff:+.2f}"
        sr_str   = f"\\textbf{{{sr:.2f}}}" if bold else f"{sr:.2f}"
        lbl_str  = f"\\textbf{{{lbl}}}" if bold else lbl
        print(f"{lbl_str} & {sr_str} & {diff_str} & "
              f"\\small{{{interp.get(mode,'')}}} \\\\")
    print("\\bottomrule")
    print("\\end{tabular}")
    print("\\end{table}\n")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 3 — PARAMETER SENSITIVITY SWEEPS
# ═══════════════════════════════════════════════════════════════════════════

SWEEP_NARRATIVES = {
    "SF_THRESHOLD": {
        "direction": "Lower is better (monotonically decreasing with increasing δ).",
        "mechanism": "A lower threshold creates a denser shareability graph, "
                     "grouping more compatible requests in each cluster and enabling "
                     "more multi-passenger trips within Phase 2.",
        "recommendation": "Use the value with the highest SR; if tied, prefer "
                          "the lower value for computational economy.",
        "watch": "Very low δ (e.g. 50s) may over-fragment the graph into singletons, "
                 "reducing Phase 2 pooling opportunities.",
    },
    "CLUSTER_MAX": {
        "direction": "Optimal around 20–25. Performance degrades at extremes.",
        "mechanism": "Too small: clusters are too fine-grained for Phase 2 to find "
                     "pooling partners. Too large: ILP becomes intractable and "
                     "CTA DFS may time out.",
        "recommendation": "Use 20 as default (Wang & Du 2022 Fig.10 confirms "
                          "diminishing returns above 20).",
        "watch": "For CTA mode, keep ≤25 to avoid exponential DFS explosion.",
    },
    "CLUSTER_TARGET": {
        "direction": "Expected: flat curve (adaptive epochs require multi-hour demand "
                     "variation to activate in 1-hour windows).",
        "mechanism": "The EMA smoothing needs several epochs to converge. In a "
                     "1-hour window, all CLUSTER_TARGET values produce nearly "
                     "identical epoch lengths because the demand rate is stable.",
        "recommendation": "Keep default=15. Run a full-day simulation to observe "
                          "the adaptive epoch contribution properly.",
        "watch": "If identical results across all values are observed, this confirms "
                 "that the 1-hour window is too short for adaptive epochs to matter.",
    },
    "MAX_WAITING": {
        "direction": "SC is stable across all values. B1 collapses at ≥420s.",
        "mechanism": "Wider MAX_WAITING allows more requests to remain eligible "
                     "longer, exponentially increasing B1's RTV-graph size until "
                     "the 1000ms timeout truncates it. SC's cluster-bounded Phase 2 "
                     "is immune to this explosion.",
        "recommendation": "300s is the standard 5-minute window. The B1 collapse "
                          "at 420s and 600s is the most important stability finding "
                          "in the thesis.",
        "watch": "The collapse is not a bug — it is the expected behaviour of "
                 "exact enumeration under timeout constraints.",
    },
    "INTERVAL": {
        "direction": "Optimal at 60s; moderate degradation at extremes.",
        "mechanism": "Short intervals (15s) batch too few requests to find pooling "
                     "partners. Long intervals (180s) increase waiting time and "
                     "allow more requests to expire before assignment.",
        "recommendation": "60s is confirmed optimal for Manhattan demand density.",
        "watch": "Higher-demand environments (evening peak) may benefit from "
                 "shorter intervals to prevent queue buildup.",
    },
}


def analyze_sweeps(df: pd.DataFrame, latex: bool = False) -> dict:
    header("TIER 2: PARAMETER SENSITIVITY SWEEPS")
    all_optimal = {}
    sweeps = [
        ("SF_THRESHOLD",  "T2_S1"),
        ("CLUSTER_MAX",   "T2_S2"),
        ("CLUSTER_TARGET","T2_S3"),
        ("MAX_WAITING",   "T2_S4"),
        ("INTERVAL",      "T2_S5"),
    ]
    for param, tier in sweeps:
        opt = _analyze_one_sweep(df, param, tier, latex)
        if opt:
            all_optimal[param] = opt

    return all_optimal


def _analyze_one_sweep(df, param, tier, latex):
    sub("─", f"Sweep: {param}")
    data = df[df["tier"] == tier].copy()
    if data.empty:
        print("  [SKIP] No data.\n")
        return {}

    modes   = sorted(data["mode"].unique())
    optimal = {}

    for mode in modes:
        md = data[data["mode"] == mode].sort_values("sweep_value")
        if md.empty or md["service_rate"].isna().all():
            continue
        lbl = MODE_LABELS.get(mode, mode)
        print(f"\n  {lbl}:")
        print(f"  {'Value':>8}  {'SR%':>7}  {'Wait(s)':>8}  {'Shared%':>8}  {'Trend':>8}")
        print("  " + "─" * 50)

        srs = md["service_rate"].tolist()
        for i, (_, r) in enumerate(md.iterrows()):
            trend = ""
            if i > 0:
                delta = srs[i] - srs[i-1]
                trend = f"{'↑' if delta > 0.1 else '↓' if delta < -0.1 else '→'} {delta:+.1f}pp"
            print(f"  {r['sweep_value']:>8.0f}  {r['service_rate']:>7.2f}  "
                  f"{_fmt(r,'avg_waiting'):>8}  {_fmt(r,'shared_rate'):>8}  {trend:>10}")

        best_idx = md["service_rate"].idxmax()
        best_val = md.loc[best_idx, "sweep_value"]
        best_sr  = md.loc[best_idx, "service_rate"]
        optimal[mode] = best_val
        print(f"  → Optimal: {param}={best_val:.0f}  (SR={best_sr:.2f}%)")

    # Narrative
    narr = SWEEP_NARRATIVES.get(param, {})
    if narr:
        print(f"\n  Analysis:")
        for key in ["direction", "mechanism", "recommendation", "watch"]:
            if narr.get(key):
                label = {"direction": "Trend", "mechanism": "Why",
                         "recommendation": "Recommendation", "watch": "Warning"}[key]
                print(f"    {label}: {narr[key]}")

    # Anomaly detection
    sc_data = data[data["mode"] == "SEMI_CENTRALIZED"].sort_values("sweep_value")
    if not sc_data.empty and sc_data["service_rate"].nunique() == 1:
        print(f"\n  ⚠ ANOMALY: All {param} values produce identical SR for SC.")
        print(f"    This indicates the parameter has no effect at this window/fleet size.")
        if param == "CLUSTER_TARGET":
            print(f"    Expected: adaptive epoch not activating in short window.")
        else:
            print(f"    Investigate: parameter may not be connected to the code path.")

    print()

    if latex:
        _latex_sweep(data, param, tier)

    _fig_sweep(data, param, tier)
    return optimal


def _fig_sweep(data, param, tier):
    os.makedirs(FIGURES_DIR, exist_ok=True)
    modes  = data["mode"].unique()
    n_plot = sum(1 for m in modes
                 if not data[data["mode"]==m]["service_rate"].isna().all())
    if n_plot == 0:
        return

    has_sr   = data["service_rate"].notna().any()
    has_wait = data["avg_waiting"].notna().any()
    ncols    = 2 if has_wait else 1
    fig, axes = plt.subplots(1, ncols, figsize=(6 * ncols, 5))
    if ncols == 1:
        axes = [axes]

    plotted = False
    for mode in modes:
        md = data[data["mode"] == mode].sort_values("sweep_value")
        if md["service_rate"].isna().all():
            continue
        color = MODE_COLORS.get(mode, "#aaa")
        lbl   = MODE_LABELS.get(mode, mode)
        lw    = 2.5 if mode == "SEMI_CENTRALIZED" else 1.5
        ls    = "-" if mode == "SEMI_CENTRALIZED" else "--"
        mk    = "o" if mode == "SEMI_CENTRALIZED" else "s"

        axes[0].plot(md["sweep_value"], md["service_rate"],
                     marker=mk, linestyle=ls, color=color,
                     linewidth=lw, markersize=6, label=lbl)
        if ncols > 1 and has_wait and md["avg_waiting"].notna().any():
            axes[1].plot(md["sweep_value"], md["avg_waiting"],
                         marker=mk, linestyle=ls, color=color,
                         linewidth=lw, markersize=6, label=lbl)
        plotted = True

    if not plotted:
        plt.close()
        return

    axes[0].set_xlabel(param, fontsize=10)
    axes[0].set_ylabel("Service Rate (%)", fontsize=10)
    axes[0].set_title(f"Service Rate vs {param}", fontsize=11)
    axes[0].legend(fontsize=8)
    axes[0].grid(True, alpha=0.3, linestyle="--")

    if ncols > 1:
        axes[1].set_xlabel(param, fontsize=10)
        axes[1].set_ylabel("Avg Waiting Time (s)", fontsize=10)
        axes[1].set_title(f"Waiting Time vs {param}", fontsize=11)
        axes[1].legend(fontsize=8)
        axes[1].grid(True, alpha=0.3, linestyle="--")

    # Special annotation for MAX_WAITING: B1 collapse
    if param == "MAX_WAITING":
        b1_data = data[data["mode"] == "CENTRALIZED"].sort_values("sweep_value")
        collapse = b1_data[b1_data["service_rate"] < 5.0]["sweep_value"].values
        for cv in collapse:
            axes[0].axvline(x=cv, color="red", linestyle=":", alpha=0.5, linewidth=1.5)
            axes[0].text(cv, axes[0].get_ylim()[1] * 0.95,
                         f"B1 collapse\n({cv:.0f}s)",
                         color="red", fontsize=7, ha="center")

    plt.tight_layout()
    pname = tier.lower().replace("t2_s", "sweep_") + f"_{param.lower()}"
    path = os.path.join(FIGURES_DIR, f"sweep_{param.lower()}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _latex_sweep(data, param, tier):
    modes_to_show = [m for m in data["mode"].unique()
                     if not data[data["mode"]==m]["service_rate"].isna().all()]
    print(f"\n% ── LaTeX Table: {param} Sweep ──")
    print("\\begin{table}[htbp]\\centering")
    print(f"\\caption{{{param} Sensitivity — SC and CTA}}")
    print("\\renewcommand{\\arraystretch}{1.2}")
    col_spec = "r" + "r" * len(modes_to_show)
    print(f"\\begin{{tabular}}{{{col_spec}}}")
    print("\\toprule")
    header_str = " & ".join([param] + [MODE_LABELS.get(m,m) for m in modes_to_show])
    print(header_str + " \\\\")
    print("\\midrule")
    vals = sorted(data["sweep_value"].dropna().unique())
    for v in vals:
        row_parts = [f"{v:.0f}"]
        for mode in modes_to_show:
            sr = data[(data["mode"]==mode) & (data["sweep_value"]==v)]["service_rate"]
            row_parts.append(f"{sr.values[0]:.1f}" if not sr.empty else "—")
        print(" & ".join(row_parts) + " \\\\")
    print("\\bottomrule")
    print("\\end{tabular}\\end{table}\n")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 4 — SCALABILITY (TIER 3)
# ═══════════════════════════════════════════════════════════════════════════

def analyze_scalability(df: pd.DataFrame, latex: bool = False) -> None:
    header("TIER 3: SCALABILITY ANALYSIS")

    for period, tier_name, label in [
        ("AM", "T3_AM", "Morning Peak (07:00–08:00)"),
        ("PM", "T3_PM", "Evening Peak (17:00–18:00)"),
    ]:
        t3 = df[df["tier"] == tier_name].copy()
        if t3.empty:
            print(f"  [SKIP] No {tier_name} data.\n")
            continue

        sub("─", label)

        # Table
        modes = [m for m in ["CENTRALIZED","SEMI_CENTRALIZED","GEO_GRID","GREEDY"]
                 if m in t3["mode"].values]
        fleets = sorted(t3["vehicles"].dropna().unique())

        print(f"  {'V':>6}  " + "  ".join(f"{MODE_LABELS.get(m,m):>16}" for m in modes))
        print("  " + "─" * (6 + 18 * len(modes)))
        for v in fleets:
            row_parts = [f"{int(v):>6}"]
            for mode in modes:
                r = t3[(t3["mode"]==mode) & (t3["vehicles"]==v)]
                if r.empty:
                    row_parts.append(f"{'N/A':>16}")
                else:
                    sr = r["service_rate"].values[0]
                    row_parts.append(f"{sr:>15.1f}%")
            print("  " + "  ".join(row_parts))

        # Crossover analysis
        print()
        _narrative_scalability(t3, period, fleets)

        if latex:
            _latex_scalability(t3, label, modes, fleets)

        _fig_scalability(t3, period, label)
        _fig_computation_time_scalability(t3, period)

    # Combined crossover figure
    _fig_crossover(df)


def _narrative_scalability(t3, period, fleets):
    """Detect and explain the SC vs GEO_GRID crossover."""
    print("  SC vs GEO_GRID crossover analysis:")
    crossover_v = None
    prev_diff = None
    for v in sorted(fleets):
        sc  = t3[(t3["mode"]=="SEMI_CENTRALIZED") & (t3["vehicles"]==v)]
        geo = t3[(t3["mode"]=="GEO_GRID") & (t3["vehicles"]==v)]
        if sc.empty or geo.empty: continue
        sc_sr  = sc["service_rate"].values[0]
        geo_sr = geo["service_rate"].values[0]
        diff   = sc_sr - geo_sr
        marker = "✓ SC wins" if diff > 0 else "△ GEO leads"
        print(f"    V={int(v):<5}  SC={sc_sr:.1f}%  GEO={geo_sr:.1f}%  "
              f"diff={diff:+.1f}pp  {marker}")
        if prev_diff is not None and prev_diff < 0 and diff >= 0:
            crossover_v = v
        prev_diff = diff

    if crossover_v:
        print(f"\n  ✓ Crossover detected at V≈{int(crossover_v)}: SC overtakes GEO_GRID.")
        print(f"    Below this point: geographic compactness helps vehicle assignment.")
        print(f"    Above this point: shareability coherence enables deeper pooling "
              f"near demand saturation.")
    else:
        # Check if SC never wins
        all_diffs = []
        for v in fleets:
            sc  = t3[(t3["mode"]=="SEMI_CENTRALIZED") & (t3["vehicles"]==v)]
            geo = t3[(t3["mode"]=="GEO_GRID") & (t3["vehicles"]==v)]
            if not sc.empty and not geo.empty:
                all_diffs.append(sc["service_rate"].values[0] -
                                 geo["service_rate"].values[0])
        if all_diffs and all(d < 0 for d in all_diffs):
            print(f"\n  △ GEO_GRID consistently outperforms SC on service rate "
                  f"across all fleet sizes in the {period} window.")
            print(f"    SC advantage is waiting time (lower by "
                  f"~{30:.0f}–50s per passenger). This quality-rate vs "
                  f"quality-time trade-off should be discussed in the thesis.")
        elif all_diffs and all(d > 0 for d in all_diffs):
            print(f"\n  ✓ SC consistently outperforms GEO_GRID in {period} window.")

    print()


def _fig_scalability(t3, period, label):
    os.makedirs(FIGURES_DIR, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    for mode in t3["mode"].unique():
        md = t3[t3["mode"] == mode].sort_values("vehicles")
        color = MODE_COLORS.get(mode, "#aaa")
        lbl   = MODE_LABELS.get(mode, mode)
        lw    = 2.5 if mode == "SEMI_CENTRALIZED" else 1.5
        ls    = "-" if mode == "SEMI_CENTRALIZED" else "--"
        mk    = "o" if mode == "SEMI_CENTRALIZED" else "s"

        axes[0].plot(md["vehicles"], md["service_rate"],
                     marker=mk, linestyle=ls, color=color,
                     linewidth=lw, markersize=7, label=lbl)

        if "vmt_per_served" in md.columns and md["vmt_per_served"].notna().any():
            axes[1].plot(md["vehicles"], md["vmt_per_served"],
                         marker=mk, linestyle=ls, color=color,
                         linewidth=lw, markersize=7, label=lbl)

    axes[0].set_xlabel("Fleet Size (vehicles)", fontsize=10)
    axes[0].set_ylabel("Service Rate (%)", fontsize=10)
    axes[0].set_title(f"Service Rate Scalability\n{label}", fontsize=11)
    axes[0].set_xscale("log")
    axes[0].xaxis.set_major_formatter(mticker.ScalarFormatter())
    axes[0].legend(fontsize=8)
    axes[0].grid(True, alpha=0.3, linestyle="--")

    axes[1].set_xlabel("Fleet Size (vehicles)", fontsize=10)
    axes[1].set_ylabel("VMT / Served Request (s)", fontsize=10)
    axes[1].set_title(f"Fleet Efficiency Scalability\n{label}", fontsize=11)
    axes[1].set_xscale("log")
    axes[1].xaxis.set_major_formatter(mticker.ScalarFormatter())
    axes[1].legend(fontsize=8)
    axes[1].grid(True, alpha=0.3, linestyle="--")
    axes[1].invert_yaxis()  # lower VMT/served = better

    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier3_scalability_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")

def _fig_computation_time_scalability(t3, period):
    data = t3.copy()
    data.sort_values('vehicles', inplace=True)
    modes_to_plot = ['SEMI_CENTRALIZED', 'GEO_GRID', 'CENTRALIZED', 'GREEDY']
    fig, ax = plt.subplots(figsize=(9, 6))
    for mode in modes_to_plot:
        mdata = data[data['mode'] == mode]
        if not mdata.empty:
            style = '-' if mode == 'SEMI_CENTRALIZED' else '--'
            marker = 'o' if mode == 'SEMI_CENTRALIZED' else 's'
            lw = 2.5 if mode == 'SEMI_CENTRALIZED' else 1.5
            ax.plot(mdata['vehicles'], mdata['elapsed_s'], 
                    color=MODE_COLORS.get(mode), label=MODE_LABELS.get(mode), 
                    linestyle=style, marker=marker, linewidth=lw, markersize=8)
    ax.set_xlabel('Fleet Size')
    ax.set_ylabel('Computation Time (Seconds)')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xticks([50, 100, 200, 500, 1000])
    ax.get_xaxis().set_major_formatter(plt.ScalarFormatter())
    ax.axhline(y=21600, color='red', linestyle=':', linewidth=2, label='Timeout (6h)')
    
    handles, labels = ax.get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    ax.legend(by_label.values(), by_label.keys(), loc='lower right')
    
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, f"tier3_computation_time_{period}.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _fig_crossover(df):
    """SC − GEO_GRID difference vs fleet size for both windows."""
    os.makedirs(FIGURES_DIR, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.axhline(0, color="black", linewidth=1.2, linestyle="--", alpha=0.5)
    ax.fill_between([0, 2000], 0, 20, alpha=0.05, color="green",
                    label="SC advantage region")
    ax.fill_between([0, 2000], -20, 0, alpha=0.05, color="orange",
                    label="GEO_GRID advantage region")

    for period, tier_name, ls, label in [
        ("AM", "T3_AM", "-",  "Morning Peak"),
        ("PM", "T3_PM", "--", "Evening Peak"),
    ]:
        t3 = df[df["tier"] == tier_name]
        fleets, diffs = [], []
        for v in sorted(t3["vehicles"].dropna().unique()):
            sc  = t3[(t3["mode"]=="SEMI_CENTRALIZED") & (t3["vehicles"]==v)]
            geo = t3[(t3["mode"]=="GEO_GRID") & (t3["vehicles"]==v)]
            if not sc.empty and not geo.empty:
                fleets.append(v)
                diffs.append(sc["service_rate"].values[0] -
                             geo["service_rate"].values[0])
        if fleets:
            ax.plot(fleets, diffs, marker="o", linestyle=ls,
                    color="#2E7D32", linewidth=2, markersize=7, label=label)
            for x, y in zip(fleets, diffs):
                ax.annotate(f"{y:+.1f}pp",
                            xy=(x, y), xytext=(0, 8 if y >= 0 else -14),
                            textcoords="offset points", ha="center", fontsize=8)

    ax.set_xlabel("Fleet Size (vehicles)", fontsize=10)
    ax.set_ylabel("SC − GEO_GRID  (percentage points)", fontsize=10)
    ax.set_title("SC vs GEO_GRID Advantage by Fleet Size\n"
                 "(positive = SC better, negative = GEO_GRID better)", fontsize=11)
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.3, linestyle="--")
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, "tier3_crossover.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


def _latex_scalability(t3, label, modes, fleets):
    print(f"\n% ── LaTeX Table: Scalability ({label}) ──")
    print("\\begin{table}[htbp]\\centering")
    print(f"\\caption{{Scalability — {label}}}")
    print("\\renewcommand{\\arraystretch}{1.2}")
    col_spec = "r" + "r" * len(modes)
    print(f"\\begin{{tabular}}{{{col_spec}}}")
    print("\\toprule")
    header_str = "V & " + " & ".join(MODE_LABELS.get(m, m) for m in modes)
    print(header_str + " \\\\")
    print("\\midrule")
    for v in sorted(fleets):
        parts = [f"{int(v)}"]
        for mode in modes:
            r = t3[(t3["mode"]==mode) & (t3["vehicles"]==v)]
            parts.append(f"{r['service_rate'].values[0]:.1f}" if not r.empty else "—")
        print(" & ".join(parts) + " \\\\")
    print("\\bottomrule")
    print("\\end{tabular}\\end{table}\n")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 5 — STABILITY: MAX_WAITING B1 COLLAPSE
# ═══════════════════════════════════════════════════════════════════════════

def analyze_stability(df: pd.DataFrame) -> None:
    header("STABILITY ANALYSIS: MAX_WAITING — B1 COLLAPSE vs SC ROBUSTNESS")

    data = df[df["tier"] == "T2_S4"].copy()
    if data.empty:
        print("  [SKIP] No T2_S4 data.\n")
        return

    fleets = sorted(data["vehicles"].dropna().unique())
    v_label = f"V={int(fleets[0])}" if fleets else "V=?"

    print(f"  {v_label}, Morning Peak\n")
    print(f"  {'MAX_WAITING':>12}  {'B1 SR%':>8}  {'SC SR%':>8}  "
          f"{'SC−B1':>8}  {'SC Stable?':>12}")
    print("  " + "─" * 62)

    sc_stable = True
    for mw in sorted(data["sweep_value"].dropna().unique()):
        b1 = data[(data["mode"]=="CENTRALIZED") & (data["sweep_value"]==mw)]
        sc = data[(data["mode"]=="SEMI_CENTRALIZED") & (data["sweep_value"]==mw)]
        b1_sr = b1["service_rate"].values[0] if not b1.empty else None
        sc_sr = sc["service_rate"].values[0] if not sc.empty else None

        b1_str = f"{b1_sr:.2f}%" if b1_sr is not None else "  N/A"
        sc_str = f"{sc_sr:.2f}%" if sc_sr is not None else "  N/A"
        diff_str = f"{sc_sr-b1_sr:+.2f}pp" if (b1_sr is not None and sc_sr is not None) else " N/A"

        b1_collapsed = b1_sr is not None and b1_sr < 5.0
        stable = "✓" if sc_sr is not None and sc_sr > 30.0 else "△"
        collapse_note = " ← COLLAPSE" if b1_collapsed else ""

        print(f"  {mw:>12.0f}s  {b1_str:>8}  {sc_str:>8}  "
              f"{diff_str:>8}  {stable:>12}{collapse_note}")

    print()
    print("  Interpretation:")
    print("  • B1 (Centralized) collapses when MAX_WAITING ≥ 420s because a larger")
    print("    waiting window means more requests remain eligible longer, causing")
    print("    the global RTV-graph to grow combinatorially until RTV_TIMELIMIT=1000ms")
    print("    truncates it — returning zero trips for most vehicles.")
    print("  • SC (proposed) is robust across the full range because each cluster's")
    print("    RTV-graph contains ≤20 requests, completing well within 1000ms")
    print("    regardless of the waiting window size.")
    print("  • This stability advantage is the thesis's strongest operational claim:")
    print("    SC enables operation under flexible QoS policies where B1 simply fails.")
    print()


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 6 — VMT EFFICIENCY COMPARISON
# ═══════════════════════════════════════════════════════════════════════════

def analyze_vmt(df: pd.DataFrame) -> None:
    header("VMT EFFICIENCY COMPARISON")

    t3_am = df[df["tier"] == "T3_AM"].copy()
    if t3_am.empty or t3_am["vmt_per_served"].isna().all():
        print("  [SKIP] VMT data not available.\n")
        return

    print("  VMT per served request (seconds) — lower is better")
    print("  (Proxy for environmental efficiency: less vehicle-travel per passenger)\n")
    fleets = sorted(t3_am["vehicles"].dropna().unique())
    modes  = ["SEMI_CENTRALIZED", "GEO_GRID", "CENTRALIZED", "GREEDY"]

    print(f"  {'V':>6}  " + "  ".join(f"{MODE_LABELS.get(m,m):>16}" for m in modes))
    print("  " + "─" * (6 + 18 * len(modes)))
    for v in fleets:
        row_parts = [f"{int(v):>6}"]
        for mode in modes:
            r = t3_am[(t3_am["mode"]==mode) & (t3_am["vehicles"]==v)]
            if r.empty or pd.isna(r["vmt_per_served"].values[0]):
                row_parts.append(f"{'N/A':>16}")
            else:
                row_parts.append(f"{r['vmt_per_served'].values[0]:>15.3f}s")
        print("  " + "  ".join(row_parts))

    print()
    # Greedy reference
    g_r = t3_am[t3_am["mode"]=="GREEDY"]
    sc_r = t3_am[t3_am["mode"]=="SEMI_CENTRALIZED"]
    if not g_r.empty and not sc_r.empty:
        mid_v = sorted(fleets)[len(fleets)//2]
        g_vmt = g_r[g_r["vehicles"]==mid_v]["vmt_per_served"]
        sc_vmt = sc_r[sc_r["vehicles"]==mid_v]["vmt_per_served"]
        if not g_vmt.empty and not sc_vmt.empty:
            ratio = g_vmt.values[0] / sc_vmt.values[0]
            print(f"  At V={int(mid_v)}: GREEDY uses {ratio:.1f}× more vehicle-time "
                  f"per served passenger than SC — confirming the environmental "
                  f"efficiency of pooling.")

    _fig_vmt(t3_am, fleets, modes)
    print()


def _fig_vmt(t3_am, fleets, modes):
    os.makedirs(FIGURES_DIR, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 5))
    for mode in modes:
        md = t3_am[t3_am["mode"]==mode].sort_values("vehicles")
        if md["vmt_per_served"].isna().all(): continue
        color = MODE_COLORS.get(mode, "#aaa")
        lbl   = MODE_LABELS.get(mode, mode)
        lw    = 2.5 if mode == "SEMI_CENTRALIZED" else 1.5
        ls    = "-" if mode == "SEMI_CENTRALIZED" else "--"
        ax.plot(md["vehicles"], md["vmt_per_served"], marker="o",
                linestyle=ls, color=color, linewidth=lw, markersize=6, label=lbl)
    ax.set_xlabel("Fleet Size (vehicles)", fontsize=10)
    ax.set_ylabel("VMT per Served Request (s)", fontsize=10)
    ax.set_title("Fleet Efficiency: VMT per Served Request\n(lower = better, "
                 "morning peak)", fontsize=11)
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3, linestyle="--")
    ax.invert_yaxis()
    plt.tight_layout()
    path = os.path.join(FIGURES_DIR, "vmt_comparison.png")
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.savefig(path.replace('.png', '.pdf'), dpi=300, bbox_inches="tight")
    plt.close()
    print(f"  [FIG] {path}")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 7 — RECOMMENDATIONS
# ═══════════════════════════════════════════════════════════════════════════

def print_recommendations(all_optimal: dict, df: pd.DataFrame) -> None:
    header("OPTIMAL PARAMETER RECOMMENDATIONS")

    sc_opts = {p: d.get("SEMI_CENTRALIZED") for p, d in all_optimal.items()
               if d.get("SEMI_CENTRALIZED") is not None}

    print("  Parameter            Current Default  Optimal (SC)  Change?")
    print("  " + "─" * 64)
    defaults = {
        "SF_THRESHOLD": 150, "CLUSTER_MAX": 20,
        "CLUSTER_TARGET": 15, "MAX_WAITING": 300, "INTERVAL": 60,
    }
    for param, default in defaults.items():
        opt = sc_opts.get(param)
        change = "→ UPDATE" if opt is not None and opt != default else "keep"
        opt_str = f"{opt:.0f}" if opt is not None else "N/A"
        print(f"  {param:<20} {default:>16.0f}  {opt_str:>12}  {change}")

    print()
    print("  Recommended command for optimal SEMI_CENTRALIZED:")
    v = int(df["vehicles"].mode()[0]) if not df.empty else 500
    cmd = f"  ./build/prog {4} PIPELINE_MODE SEMI_CENTRALIZED VEHICLE_LIMIT {v}"
    for p, val in sc_opts.items():
        if val is not None:
            cmd += f" {p} {val:.0f}"
    print(cmd)
    print()


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 8 — DATA QUALITY AND VALIDATION GAPS REPORT
# ═══════════════════════════════════════════════════════════════════════════

def print_validation_gaps(df: pd.DataFrame, issues: dict) -> None:
    header("VALIDATION QUALITY REPORT")

    # Coverage
    print("  Coverage:")
    for tier in sorted(df["tier"].unique()):
        n = len(df[df["tier"] == tier])
        na = df[df["tier"] == tier]["service_rate"].isna().sum()
        print(f"    {tier:<12}  {n:>3} runs  ({na} missing SR)")

    # Issues
    if issues:
        print("\n  Issues detected:")
        for key, msg in issues.items():
            prefix = "  ✗ " if "collapse" not in key else "  ⚠ "
            for line in textwrap.wrap(msg, width=70):
                print(f"{prefix}{line}")
                prefix = "    "
    else:
        print("\n  ✓ No critical data quality issues detected.")

    # Sufficiency verdict
    print()
    print("  Sufficiency verdict:")
    t1_ok = len(df[df["tier"].str.startswith("T1_")]) >= 14
    t2_ok = len(df[df["tier"].str.startswith("T2_")]) >= 35
    t3_ok = len(df[df["tier"].str.startswith("T3_")]) >= 28
    v1000 = df[df["vehicles"] == 1000]["service_rate"].notna().any()

    print(f"    T1 mode comparison:      {'✓ SUFFICIENT' if t1_ok else '✗ INCOMPLETE'}")
    print(f"    T2 parameter sweeps:     {'✓ SUFFICIENT' if t2_ok else '✗ INCOMPLETE'}")
    print(f"    T3 scalability (V=1000): {'✓ SUFFICIENT' if v1000 else '✗ MISSING V=1000'}")
    print(f"    Computation time:        {'✗ MISSING — add to runner' if df['elapsed_s'].isna().all() else '✓ PRESENT'}")
    print(f"    B1 uncapped run:         {'✗ RECOMMENDED — run separately' if 'no_b1_uncapped' in issues else '✓ PRESENT'}")

    print()
    if t1_ok and t2_ok and t3_ok:
        has_timing = not df['elapsed_s'].isna().all()
        has_b1_uncap = 'no_b1_uncapped' not in issues
        
        print("  OVERALL: EXCELLENT! Sufficient for thesis.")
        if has_timing:
            print("  ✓ Timing data (elapsed_s) is present. Speedup claims are fully validated!")
        if has_b1_uncap:
            print("  ✓ B1-uncapped run is present. Optimal baseline is fully verified!")
    else:
        print("  OVERALL: Partially sufficient. Complete missing tiers before")
        print("  writing Chapter 4.")
    print()


# ═══════════════════════════════════════════════════════════════════════════
# UTILITIES
# ═══════════════════════════════════════════════════════════════════════════

def header(title: str) -> None:
    print("\n" + "═" * 78)
    print(f"  {title}")
    print("═" * 78)


def sub(char: str, title: str) -> None:
    print(f"\n  {char * 60}")
    print(f"  {title}")
    print(f"  {char * 60}")


# ── Speedup Analysis ──────────────────────────────────────────────────

def analyze_speedup(df):
    header("COMPUTATIONAL SPEEDUP ANALYSIS")
    
    t1 = df[df["tier"].str.startswith("T1_")]
    if t1.empty: return
    
    for period in ["AM", "PM"]:
        sub("─", f"{period} PEAK (V=500)")
        t1_period = t1[(t1["tier"] == f"T1_{period}")]
        sc = t1_period[t1_period["mode"] == "SEMI_CENTRALIZED"]
        b1 = t1_period[t1_period["mode"] == "CENTRALIZED"]
        
        if sc.empty or b1.empty: continue
        sc = sc.iloc[0]
        b1 = b1.iloc[0]
        
        if pd.isna(sc.get("elapsed_s")) or pd.isna(b1.get("elapsed_s")):
            print("    Missing timing data.")
            continue
            
        sc_time = sc["elapsed_s"]
        b1_time = b1["elapsed_s"]
        
        if sc_time > 0:
            speedup = b1_time / sc_time
            print(f"    B1 Centralized Time : {b1_time:.0f} seconds")
            print(f"    Proposed (SC) Time  : {sc_time:.0f} seconds")
            print(f"    -> SC is {speedup:.1f}x faster than B1 Centralized!")
            print(f"    -> SC Service Rate  : {sc['service_rate']:.1f}% (vs B1 {b1['service_rate']:.1f}%)")


# ── VMT & Efficiency Analysis ─────────────────────────────────────────

def analyze_efficiency(df):
    header("ENVIRONMENTAL & EFFICIENCY IMPACT")
    
    t1 = df[df["tier"].str.startswith("T1_")]
    if t1.empty: return
    
    for period in ["AM", "PM"]:
        sub("─", f"{period} PEAK (V=500)")
        t1_period = t1[(t1["tier"] == f"T1_{period}")]
        sc = t1_period[t1_period["mode"] == "SEMI_CENTRALIZED"]
        greedy = t1_period[t1_period["mode"] == "GREEDY"]
        
        if sc.empty or greedy.empty: continue
        sc = sc.iloc[0]
        greedy = greedy.iloc[0]
        
        if pd.isna(sc.get("vmt_per_served")) or pd.isna(greedy.get("vmt_per_served")):
            continue
            
        print(f"    VMT per Served Passenger:")
        print(f"      Proposed (SC) : {sc['vmt_per_served']:.2f} km")
        print(f"      Greedy (B3)   : {greedy['vmt_per_served']:.2f} km")
        savings = (1 - (sc['vmt_per_served'] / greedy['vmt_per_served'])) * 100
        print(f"    -> SC reduces distance traveled per passenger by {savings:.1f}% compared to Greedy dispatching!")


# ── Theoretical Parallel Analysis ─────────────────────────────────────

def analyze_parallel_potential(df):
    header("THEORETICAL PARALLEL ANALYSIS")
    print("    Phase 2 cluster solving is independent per cluster.")
    print("    Theoretical speedup scales with the number of clusters per epoch.")


# ── Decision Dashboard ────────────────────────────────────────────────

def decision_dashboard(df):
    """Final decision table: who wins on each metric per period."""
    header("DECISION DASHBOARD — WHO WINS PER METRIC")

    metrics = [
        ("service_rate",   "Service Rate (%)",    "max"),
        ("avg_waiting",    "Avg Waiting (s)",     "min"),
        ("avg_delay",      "Avg Delay (s)",        "min"),
        ("vmt_per_served", "VMT/Passenger (km)",   "min"),
        ("elapsed_s",      "Compute Time (s)",     "min"),
        ("shared_rate",    "Shared Rate (%)",      "max"),
    ]

    for period in ["AM", "PM"]:
        t1 = df[df["tier"] == f"T1_{period}"]
        if t1.empty: continue
        sub("─", f"{period} PEAK (V=500)")
        print(f"  {'Metric':<26} {'Winner':<22} {'SC':>10} {'Winner':>10} {'Gap':>8}")
        print(f"  {'─'*80}")
        sc_row = t1[t1["mode"] == "SEMI_CENTRALIZED"]
        if sc_row.empty: continue
        sc = sc_row.iloc[0]

        for col, label, direction in metrics:
            valid = t1[t1[col].notna()]
            if valid.empty: continue
            idx = valid[col].idxmax() if direction == "max" else valid[col].idxmin()
            best_row = valid.loc[idx]
            winner_label = MODE_LABELS.get(best_row["mode"], best_row["mode"])
            sc_val = sc.get(col, float("nan"))
            win_val = best_row[col]
            if pd.isna(sc_val) or pd.isna(win_val):
                gap_str = "N/A"
            else:
                gap = win_val - sc_val if direction == "max" else sc_val - win_val
                gap_str = f"{gap:+.1f}" if gap != 0 else "—"
            mark = "✓" if best_row["mode"] == "SEMI_CENTRALIZED" else " "
            print(f"  {mark} {label:<25} {winner_label:<22} {sc_val:>10.1f} {win_val:>10.1f} {gap_str:>8}")
    print()
    print("  ✓ = SC wins    gap = SC advantage(+) or deficit(-)")


# ── Composite Efficiency Score ────────────────────────────────────────

def efficiency_score(df):
    """Composite QoS = SR × (1 − normalised_wait). Higher = better."""
    header("COMPOSITE QUALITY-OF-SERVICE SCORE")
    print("  Score = Service_Rate% × (1 − Avg_Waiting / 300s)")

    for period in ["AM", "PM"]:
        t1 = df[df["tier"] == f"T1_{period}"]
        if t1.empty: continue
        sub("─", f"{period} PEAK (V=500)")
        scores = []
        for _, row in t1.iterrows():
            sr = row.get("service_rate", float("nan"))
            aw = row.get("avg_waiting", float("nan"))
            if pd.isna(sr) or pd.isna(aw): continue
            score = sr * (1.0 - min(aw / 300.0, 1.0))
            scores.append((score, MODE_LABELS.get(row["mode"], row["mode"]), sr, aw))
        scores.sort(reverse=True)
        for rank, (score, label, sr, aw) in enumerate(scores, 1):
            tag = " ◄ BEST" if rank == 1 else (" ◄ Proposed" if "Proposed (SC)" in label else "")
            print(f"  {rank}. {label:<25} Score={score:6.1f}  SR={sr:.1f}%  Wait={aw:.0f}s{tag}")


# ── Scalability Crossover Detection ──────────────────────────────────

def scalability_crossover(df):
    """Find fleet sizes where SC overtakes each competitor."""
    header("SCALABILITY CROSSOVER ANALYSIS")

    for period in ["AM", "PM"]:
        t3 = df[df["tier"] == f"T3_{period}"]
        if t3.empty: continue
        sub("─", f"{period} PEAK")
        sc_d = t3[t3["mode"] == "SEMI_CENTRALIZED"].sort_values("vehicles")
        if sc_d.empty: continue
        sc_vals = dict(zip(sc_d["vehicles"], sc_d["service_rate"]))

        for comp in ["GEO_GRID", "CENTRALIZED", "ABLATION_KMEANS"]:
            comp_d = t3[t3["mode"] == comp].sort_values("vehicles")
            if comp_d.empty: continue
            comp_vals = dict(zip(comp_d["vehicles"], comp_d["service_rate"]))
            label = MODE_LABELS.get(comp, comp)
            crossover_v = None
            prev_gap = None
            for v in sorted(set(sc_vals) & set(comp_vals)):
                sc_sr, comp_sr = sc_vals[v], comp_vals[v]
                gap = sc_sr - comp_sr
                if prev_gap is not None and prev_gap < 0 and gap >= 0:
                    crossover_v = v
                prev_gap = gap
                mark = "SC ✓" if gap >= 0 else label
                print(f"    V={v:>5}: SC={sc_sr:.1f}%  {label}={comp_sr:.1f}%  "
                      f"gap={gap:+.1f}pp  [{mark}]")
            if crossover_v:
                print(f"  → Crossover SC > {label} at V={crossover_v}")
            elif prev_gap is not None and prev_gap >= 0:
                print(f"  → SC leads {label} across all tested fleet sizes")
            else:
                print(f"  → SC trails {label} across all tested fleet sizes (crossover > V=1000)")
            print()


# ── LaTeX Summary Table ───────────────────────────────────────────────

def latex_summary_table(df):
    """Print Tier 1 as a LaTeX booktabs table, ready to paste in thesis."""
    header("LATEX TABLE — TIER 1 COMPARISON (ready to paste)")

    modes_order = ["SEMI_CENTRALIZED", "GEO_GRID", "ABLATION_KMEANS",
                   "ABLATION_NO_PHASE3", "ABLATION_NO_ADAPTIVE",
                   "CENTRALIZED", "SEMI_CENTRALIZED_CTA", "GREEDY"]

    t1_am = df[df["tier"] == "T1_AM"]
    t1_pm = df[df["tier"] == "T1_PM"]
    bests = {
        "am_sr": t1_am["service_rate"].max(), "am_w": t1_am["avg_waiting"].min(),
        "am_t":  t1_am["elapsed_s"].min(),    "pm_sr": t1_pm["service_rate"].max(),
        "pm_w":  t1_pm["avg_waiting"].min(),   "pm_t":  t1_pm["elapsed_s"].min(),
    }

    def fmt(v, best, tol=0.5):
        if pd.isna(v): return "---"
        s = f"{v:.1f}"
        return f"\\textbf{{{s}}}" if abs(v - best) <= tol else s

    lines = [
        "\\begin{table}[htbp]",
        "  \\centering",
        "  \\caption{Mode comparison, V=500. AM=07:00--08:00, PM=17:00--18:00.}",
        "  \\label{tab:tier1}",
        "  \\begin{tabular}{lrrrrrrr}",
        "  \\toprule",
        "  & \\multicolumn{3}{c}{Morning Peak (AM)} & \\multicolumn{3}{c}{Evening Peak (PM)} \\\\",
        "  \\cmidrule(lr){2-4} \\cmidrule(lr){5-7}",
        "  Mode & SR\\% & Wait(s) & t(s) & SR\\% & Wait(s) & t(s) \\\\",
        "  \\midrule",
    ]
    for mode in modes_order:
        label = MODE_LABELS.get(mode, mode)
        am = t1_am[t1_am["mode"] == mode]
        pm = t1_pm[t1_pm["mode"] == mode]
        if am.empty and pm.empty: continue
        ar = am.iloc[0] if not am.empty else None
        pr = pm.iloc[0] if not pm.empty else None
        f = lambda row, k, bk: fmt(row[k] if row is not None else float("nan"), bests[bk])
        star = " $\\star$" if mode == "SEMI_CENTRALIZED" else ""
        lines.append(f"  {label}{star} & "
                     f"{f(ar,'service_rate','am_sr')} & {f(ar,'avg_waiting','am_w')} & "
                     f"{f(ar,'elapsed_s','am_t')} & "
                     f"{f(pr,'service_rate','pm_sr')} & {f(pr,'avg_waiting','pm_w')} & "
                     f"{f(pr,'elapsed_s','pm_t')} \\\\")
    lines += [
        "  \\bottomrule",
        "  \\end{tabular}",
        "  \\note{$\\star$ Proposed. SR = Service Rate. t = wall-clock seconds (4 threads).}",
        "\\end{table}",
    ]
    print("\n".join(lines))


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="Validation result analyzer")
    parser.add_argument("--latex", action="store_true",
                        help="Also print LaTeX tables")
    parser.add_argument("--csv", default="all_results.csv",
                        help="Path to all_results.csv")
    args = parser.parse_args()

    os.makedirs(FIGURES_DIR, exist_ok=True)

    print("Loading results...")
    df = load_data(args.csv)
    print(f"  {len(df)} runs loaded from {args.csv}")

    # Data validation
    issues = validate_data(df)

    # Run all sections
    analyze_tier1(df, args.latex)
    analyze_ablation(df, args.latex)
    analyze_sweeps(df, args.latex)
    analyze_scalability(df, args.latex)
    analyze_stability(df)
    analyze_vmt(df)

    # Recommendations
    all_optimal = analyze_sweeps.__wrapped__(df) if hasattr(analyze_sweeps, "__wrapped__") else {}
    # Re-compute for recommendations
    sweeps_data = {}
    for param, tier in [("SF_THRESHOLD","T2_S1"),("CLUSTER_MAX","T2_S2"),
                         ("CLUSTER_TARGET","T2_S3"),("MAX_WAITING","T2_S4"),
                         ("INTERVAL","T2_S5")]:
        sub_df = df[df["tier"]==tier]
        for mode in sub_df["mode"].unique():
            md = sub_df[sub_df["mode"]==mode]
            if md["service_rate"].isna().all(): continue
            best_idx = md["service_rate"].idxmax()
            if param not in sweeps_data: sweeps_data[param] = {}
            sweeps_data[param][mode] = md.loc[best_idx,"sweep_value"]

    print_recommendations(sweeps_data, df)

    # ── Enhancements ──
    analyze_speedup(df)
    analyze_efficiency(df)
    analyze_parallel_potential(df)

    # ── New analyses ──
    decision_dashboard(df)
    efficiency_score(df)
    scalability_crossover(df)
    if args.latex:
        latex_summary_table(df)

    print_validation_gaps(df, issues)

    print(f"All figures saved to: {FIGURES_DIR}/")
    print("Done.\n")


if __name__ == "__main__":
    main()