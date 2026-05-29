"""
Regenerate Tier 2 sweep figures — DUAL PANEL style (SR left, AvgWait right).
Matches the original figure style used in the thesis.
"""
import os, re, sys
import matplotlib.pyplot as plt
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

base = r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\validation_results'
out_dir = r'c:\Users\bmlla\OneDrive\Desktop\mastre\redaction\images'

plt.style.use('ggplot')
plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 12,
    'axes.labelsize': 14,
    'axes.titlesize': 14,
    'axes.titleweight': 'bold',
    'xtick.labelsize': 12,
    'ytick.labelsize': 12,
    'legend.fontsize': 11,
    'figure.dpi': 300,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight'
})

BLUE = '#1a5fa8'
ORANGE = '#e07b30'
RED  = '#c0392b'
GREY = '#7f8c8d'

def extract_metrics(results_dir):
    rlog = os.path.join(results_dir, 'results.log')
    if not os.path.exists(rlog):
        return None
    with open(rlog, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    sr = re.findall(r'Service Rate\s+([\d.]+)', content)
    aw = re.findall(r'Avg Waiting\s+([\d.]+)', content)
    efile = os.path.join(results_dir, 'elapsed.txt')
    elapsed = 0
    if os.path.exists(efile):
        with open(efile, encoding='utf-8-sig') as f:
            txt = f.read().strip().replace('\ufeff', '')
            try: elapsed = float(txt)
            except: elapsed = 0
    return {
        'sr': float(sr[-1]) if sr else 0,
        'aw': float(aw[-1]) if aw else 0,
        'elapsed': elapsed
    }


def plot_sweep_dual_panel(sweep_id, param_name, param_label, values, dir_template, filename):
    """Dual-panel figure: SR (left panel) and AvgWait (right panel) — original thesis style."""
    srs, aws = [], []
    for v in values:
        d = os.path.join(base, sweep_id, dir_template.format(v))
        m = extract_metrics(d)
        srs.append(m['sr'] if m else 0)
        aws.append(m['aw'] if m else 0)
    
    x = np.arange(len(values))
    labels = [str(v) for v in values]
    best_idx = int(np.argmax(srs))
    
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    
    # ─── Left panel: Service Rate ───
    bars1 = ax1.bar(x, srs, color=BLUE, alpha=0.85, edgecolor='black', linewidth=0.5, width=0.6)
    for i, bar in enumerate(bars1):
        weight = 'bold' if i == best_idx else 'normal'
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.15,
                f'{srs[i]:.1f}%', ha='center', va='bottom', fontsize=10, fontweight=weight)
    
    ax1.set_xlabel(param_label)
    ax1.set_ylabel('Service Rate (%)')
    ax1.set_title('Service Rate')
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    sr_min = min(srs) - 2
    sr_max = max(srs) + 2.5
    ax1.set_ylim(sr_min, sr_max)
    ax1.grid(axis='y', linestyle='--', alpha=0.5)
    ax1.grid(axis='x', visible=False)
    
    # ─── Right panel: Average Waiting Time ───
    bars2 = ax2.bar(x, aws, color=ORANGE, alpha=0.85, edgecolor='black', linewidth=0.5, width=0.6)
    for i, bar in enumerate(bars2):
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.3,
                f'{aws[i]:.0f}s', ha='center', va='bottom', fontsize=10)
    
    ax2.set_xlabel(param_label)
    ax2.set_ylabel('Average Waiting Time (s)')
    ax2.set_title('Average Waiting Time')
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    aw_min = min(aws) - 10 if min(aws) > 15 else 0
    aw_max = max(aws) + 10
    ax2.set_ylim(aw_min, aw_max)
    ax2.grid(axis='y', linestyle='--', alpha=0.5)
    ax2.grid(axis='x', visible=False)
    
    plt.suptitle(f'Effect of {param_name} on Performance (AM Peak, V=1000)',
                 fontsize=15, fontweight='bold', y=1.02)
    plt.tight_layout()
    outpath = os.path.join(out_dir, filename)
    plt.savefig(outpath)
    plt.close()
    print(f'  Saved: {filename} (best={values[best_idx]}, SR={srs[best_idx]:.2f}%)')


# ═══════════════════════════════════════════════════════
# S1: SF_THRESHOLD
# ═══════════════════════════════════════════════════════
print('S1: SF_THRESHOLD')
plot_sweep_dual_panel('T2_S1', r'$\delta$', r'Shareability Threshold $\delta$',
    [100, 200, 300, 400, 500],
    'T2_S1_SEMI_CENTRALIZED_V1000_SF_THRESHOLD_{}',
    'sweep_sf_threshold.png')

# ═══════════════════════════════════════════════════════
# S2: CLUSTER_MAX
# ═══════════════════════════════════════════════════════
print('S2: CLUSTER_MAX')
plot_sweep_dual_panel('T2_S2', r'$C_{\max}$', r'Maximum Cluster Size $C_{\max}$',
    [10, 15, 20, 25, 30],
    'T2_S2_SEMI_CENTRALIZED_V1000_CLUSTER_MAX_{}',
    'sweep_cluster_max.png')

# ═══════════════════════════════════════════════════════
# S3: CLUSTER_TARGET
# ═══════════════════════════════════════════════════════
print('S3: CLUSTER_TARGET')
plot_sweep_dual_panel('T2_S3', r'$C_{\text{target}}$', r'Cluster Target Size $C_{\text{target}}$',
    [5, 10, 15, 20, 30],
    'T2_S3_SEMI_CENTRALIZED_V1000_CLUSTER_TARGET_{}',
    'sweep_cluster_target.png')

# ═══════════════════════════════════════════════════════
# S4: MAX_WAITING (multi-mode — line plots, dual panel)
# ═══════════════════════════════════════════════════════
print('S4: MAX_WAITING')
import matplotlib.lines as mlines

values_mw = [120, 180, 300, 420, 600]
modes_s4 = {
    'SEMI_CENTRALIZED': ('SC (Proposed)', BLUE, '-', 'o', 2.5),
    'CENTRALIZED':      ('Centralized (B1)', RED, '--', 's', 1.5),
    'GREEDY':           ('Greedy (B3)', GREY, '--', '^', 1.5),
}

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))

for mode, (label, color, ls, mk, lw) in modes_s4.items():
    srs, aws = [], []
    for v in values_mw:
        d = os.path.join(base, 'T2_S4', f'T2_S4_{mode}_V1000_MAX_WAITING_{v}')
        m = extract_metrics(d)
        srs.append(m['sr'] if m else float('nan'))
        aws.append(m['aw'] if m else float('nan'))
    
    ax1.plot(values_mw, srs, color=color, label=label, linestyle=ls, marker=mk, linewidth=lw, markersize=8)
    valid = [(v, a) for v, a in zip(values_mw, aws) if a > 0]
    if valid:
        ax2.plot([x[0] for x in valid], [x[1] for x in valid],
                color=color, label=label, linestyle=ls, marker=mk, linewidth=lw, markersize=8)

ax1.annotate('Combinatorial\nCollapse', xy=(420, 0), xytext=(450, 25),
            arrowprops=dict(facecolor=RED, shrink=0.05, width=1.5, headwidth=6),
            fontsize=10, color=RED, fontweight='bold')

ax1.set_xlabel(r'Maximum Waiting Time $\Omega$ (s)')
ax1.set_ylabel('Service Rate (%)')
ax1.set_title('Service Rate')
ax1.set_ylim(-5, 100)
ax1.legend(loc='center right')
ax1.grid(axis='y', linestyle='--', alpha=0.5)

ax2.set_xlabel(r'Maximum Waiting Time $\Omega$ (s)')
ax2.set_ylabel('Average Waiting Time (s)')
ax2.set_title('Average Waiting Time')
ax2.legend(loc='upper left')
ax2.grid(axis='y', linestyle='--', alpha=0.5)

plt.suptitle(r'Effect of Maximum Waiting Time $\Omega$ on Performance (AM Peak, V=1000)',
             fontsize=15, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(os.path.join(out_dir, 'sweep_max_waiting.png'))
plt.close()
print('  Saved: sweep_max_waiting.png')

# ═══════════════════════════════════════════════════════
# S5: INTERVAL
# ═══════════════════════════════════════════════════════
print('S5: INTERVAL')
plot_sweep_dual_panel('T2_S5', 'Epoch Interval', 'Epoch Interval (seconds)',
    [15, 30, 60, 120, 180],
    'T2_S5_SEMI_CENTRALIZED_V1000_INTERVAL_{}',
    'sweep_interval.png')

print('\nAll 5 sweep figures regenerated in DUAL-PANEL style!')
