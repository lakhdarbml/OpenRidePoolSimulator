import pandas as pd
import matplotlib.pyplot as plt

import os
import matplotlib.lines as mlines

# Create output directory
output_dir = 'validation_results/publication_figures'
os.makedirs(output_dir, exist_ok=True)

# Styling for publication-ready scientific figures
plt.style.use('ggplot')
plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 12,
    'axes.labelsize': 14,
    'axes.titlesize': 16,
    'axes.titleweight': 'bold',
    'xtick.labelsize': 12,
    'ytick.labelsize': 12,
    'legend.fontsize': 11,
    'figure.dpi': 300,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight'
})

COLORS = {
    'SEMI_CENTRALIZED':      '#1a5fa8',  # dominant blue — proposed method
    'GEO_GRID':              '#e07b30',  # orange
    'CENTRALIZED':           '#c0392b',  # red
    'GREEDY':                '#7f8c8d',  # grey
    'ABLATION_NO_ADAPTIVE':  '#5dade2',  # light blue
    'ABLATION_NO_PHASE3':    '#27ae60',  # green
    'ABLATION_KMEANS':       '#f39c12',  # amber
    'SEMI_CENTRALIZED_CTA':  '#8e44ad',  # purple
}

LABELS = {
    'SEMI_CENTRALIZED':      'SC (Proposed)',
    'GEO_GRID':              'GEO-GRID (B2)',
    'CENTRALIZED':           'Centralized (B1)',
    'GREEDY':                'Greedy (B3)',
    'ABLATION_NO_ADAPTIVE':  'A1: No Adaptive Epochs',
    'ABLATION_NO_PHASE3':    'A2: No Phase 3',
    'ABLATION_KMEANS':       'A3: K-Means',
    'SEMI_CENTRALIZED_CTA':  'CTA',
}

# Load and clean data
df = pd.read_csv('validation_results/all_results_complete.csv')

# Filter unavailable data
df = df[df['service_rate'] != -1].copy()
# Cast sweep_value to float
df['sweep_value'] = pd.to_numeric(df['sweep_value'], errors='coerce')
# Mark timeouts
df['timeout'] = df['elapsed_s'] >= 21600

def save_fig(name):
    print(f"Generating {name}...")
    plt.savefig(os.path.join(output_dir, f'{name}.png'))
    plt.savefig(os.path.join(output_dir, f'{name}.pdf'))  # Also save PDF for LaTeX
    plt.close()

# ---------------------------------------------------------
# Figure 1 & 2: Mode Comparison (T1_AM / T1_PM)
# ---------------------------------------------------------
def plot_tier1(peak='AM', fignum=1):
    tier = f'T1_{peak}'
    data = df[df['tier'] == tier].sort_values('service_rate', ascending=False)
    
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.bar(data['mode'], data['service_rate'], 
                  color=[COLORS.get(m, '#000000') for m in data['mode']],
                  edgecolor='black', linewidth=0.5)
    
    # Annotate values and timeouts
    for i, bar in enumerate(bars):
        val = bar.get_height()
        is_timeout = data.iloc[i]['timeout']
        text = f"{val:.1f}%"
        
        # Highlight proposed method
        fontweight = 'bold' if data.iloc[i]['mode'] == 'SEMI_CENTRALIZED' else 'normal'
        
        ax.text(bar.get_x() + bar.get_width()/2, val + 1.5, text, 
                ha='center', va='bottom', fontsize=11, fontweight=fontweight)
        
        if is_timeout:
            ax.text(bar.get_x() + bar.get_width()/2, val/2, "TIMEOUT\n(6h)", 
                    ha='center', va='center', fontsize=9, color='white', 
                    fontweight='bold', bbox=dict(facecolor='black', alpha=0.5, boxstyle='round,pad=0.2'))
    
    ax.set_ylabel('Service Rate (%)')
    ax.set_title(f'Mode Comparison — {peak} Peak (V=1000)')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([LABELS.get(m, m) for m in data['mode']], rotation=35, ha='right')
    ax.set_ylim(0, 105)
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    
    save_fig(f'Fig{fignum}_Mode_Comparison_{peak}')

plot_tier1('AM', 1)
plot_tier1('PM', 2)

# ---------------------------------------------------------
# Figure 3: Ablation Study
# ---------------------------------------------------------
def plot_ablation():
    ablation_modes = ['SEMI_CENTRALIZED', 'ABLATION_NO_ADAPTIVE', 'ABLATION_NO_PHASE3', 'ABLATION_KMEANS']
    data = df[(df['tier'] == 'T1_AM') & (df['mode'].isin(ablation_modes))].copy()
    data['order'] = pd.Categorical(data['mode'], categories=ablation_modes, ordered=True)
    data = data.sort_values('order')
    
    fig, ax = plt.subplots(figsize=(8, 6))
    bars = ax.bar(data['mode'], data['service_rate'], 
                  color=[COLORS.get(m) for m in data['mode']], width=0.6,
                  edgecolor='black', linewidth=0.5)
    
    for bar in bars:
        val = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, val + 0.1, f"{val:.2f}%", 
                ha='center', va='bottom', fontweight='bold', fontsize=12)
        
    ax.set_ylabel('Service Rate (%)')
    ax.set_title('Ablation Study — Contribution of Components (AM Peak)')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([LABELS.get(m) for m in data['mode']], rotation=15, ha='right')
    ax.set_ylim(85, 95) # Zoomed in to show differences
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    
    save_fig('Fig3_Ablation_AM')

plot_ablation()

# ---------------------------------------------------------
# Figure 4: Sensitivity to Maximum Waiting Time
# ---------------------------------------------------------
def plot_max_waiting():
    data = df[(df['tier'] == 'T2_S4') & (df['mode'].isin(['SEMI_CENTRALIZED', 'CENTRALIZED', 'GREEDY']))].copy()
    data.sort_values('sweep_value', inplace=True)
    
    fig, ax = plt.subplots(figsize=(9, 6))
    
    has_timeout = False
    
    for mode in ['SEMI_CENTRALIZED', 'CENTRALIZED', 'GREEDY']:
        mdata = data[data['mode'] == mode]
        if not mdata.empty:
            is_proposed = mode == 'SEMI_CENTRALIZED'
            style = '-' if is_proposed else '--'
            marker = 'o' if is_proposed else 's'
            lw = 2.5 if is_proposed else 1.5
            
            ax.plot(mdata['sweep_value'], mdata['service_rate'], 
                    color=COLORS[mode], label=LABELS[mode], 
                    linestyle=style, marker=marker, linewidth=lw, markersize=8)
            
            # Highlight timeouts for centralized
            timeouts = mdata[mdata['timeout'] == True]
            if not timeouts.empty:
                has_timeout = True
                ax.scatter(timeouts['sweep_value'], timeouts['service_rate'], 
                           color='white', edgecolors=COLORS[mode], marker='X', s=150, zorder=5, linewidths=1.5)
                # Add text annotation near the timeout drop
                if mode == 'CENTRALIZED':
                    ax.annotate('Combinatorial Collapse\n(Timeout)', xy=(420, 5), xytext=(450, 20),
                                arrowprops=dict(facecolor='black', shrink=0.05, width=1.5, headwidth=6),
                                fontsize=10, color=COLORS['CENTRALIZED'], fontweight='bold')
                    
    ax.set_xlabel(r'Maximum Waiting Time $\Omega$ (s)')
    ax.set_ylabel('Service Rate (%)')
    ax.set_title('Sensitivity to Maximum Waiting Time (AM Peak)')
    ax.set_ylim(-5, 100)
    
    handles, labels = ax.get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    
    if has_timeout:
        timeout_marker = mlines.Line2D([], [], color='black', marker='X', linestyle='None',
                                      markersize=10, markerfacecolor='white', markeredgecolor='black', 
                                      label='Timed Out (6h)')
        by_label['Timed Out (6h)'] = timeout_marker
        
    ax.legend(by_label.values(), by_label.keys(), loc='center right')
    save_fig('Fig4_Sensitivity_MaxWaiting')

plot_max_waiting()

# ---------------------------------------------------------
# Figure 5 & 6: Scalability AM & PM
# ---------------------------------------------------------
def plot_scalability(peak='AM', fignum=5):
    tier = f'T3_{peak}'
    data = df[df['tier'] == tier].copy()
    data.sort_values('vehicles', inplace=True)
    
    modes_to_plot = ['SEMI_CENTRALIZED', 'GEO_GRID', 'CENTRALIZED', 'GREEDY']
    
    fig, ax = plt.subplots(figsize=(9, 6))
    has_timeout = False
    
    for mode in modes_to_plot:
        mdata = data[data['mode'] == mode]
        if not mdata.empty:
            is_proposed = mode == 'SEMI_CENTRALIZED'
            style = '-' if is_proposed else '--'
            marker = 'o' if is_proposed else 's'
            lw = 2.5 if is_proposed else 1.5
            
            ax.plot(mdata['vehicles'], mdata['service_rate'], 
                    color=COLORS[mode], label=LABELS[mode], 
                    linestyle=style, marker=marker, linewidth=lw, markersize=8)
            
            timeouts = mdata[mdata['timeout'] == True]
            if not timeouts.empty:
                has_timeout = True
                ax.scatter(timeouts['vehicles'], timeouts['service_rate'], 
                           color='white', edgecolors=COLORS[mode], marker='X', s=150, zorder=5, linewidths=1.5)

    ax.set_xlabel('Fleet Size $|\mathcal{V}|$ (Vehicles)')
    ax.set_ylabel('Service Rate (%)')
    ax.set_title(f'Scalability — Service Rate vs Fleet Size ({peak} Peak)')
    ax.set_xscale('log')
    ax.set_xticks([50, 100, 200, 500, 1000])
    ax.get_xaxis().set_major_formatter(plt.ScalarFormatter())
    ax.set_ylim(-5, 100)
    
    handles, labels = ax.get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    
    if has_timeout:
        timeout_marker = mlines.Line2D([], [], color='black', marker='X', linestyle='None',
                                      markersize=10, markerfacecolor='white', markeredgecolor='black', 
                                      label='Timed Out (6h)')
        by_label['Timed Out (6h)'] = timeout_marker
        
    ax.legend(by_label.values(), by_label.keys(), loc='upper left')
    
    # Add crossover annotation if AM
    if peak == 'AM':
        ax.annotate('Scalability\nCrossover', xy=(500, 54), xytext=(200, 70),
                    arrowprops=dict(facecolor='black', shrink=0.05, width=1.5, headwidth=6),
                    fontsize=10, fontweight='bold')
    
    save_fig(f'Fig{fignum}_Scalability_{peak}')

plot_scalability('AM', 5)
plot_scalability('PM', 6)

print("All figures successfully generated in validation_results/publication_figures/")

# ---------------------------------------------------------
# Figure 7: Computation Time Scalability (AM)
# ---------------------------------------------------------
def plot_time_scalability(peak='AM'):
    tier = f'T3_{peak}'
    data = df[df['tier'] == tier].copy()
    data.sort_values('vehicles', inplace=True)
    
    modes_to_plot = ['SEMI_CENTRALIZED', 'GEO_GRID', 'CENTRALIZED', 'GREEDY']
    
    fig, ax = plt.subplots(figsize=(9, 6))
    
    for mode in modes_to_plot:
        mdata = data[data['mode'] == mode]
        if not mdata.empty:
            is_proposed = mode == 'SEMI_CENTRALIZED'
            style = '-' if is_proposed else '--'
            marker = 'o' if is_proposed else 's'
            lw = 2.5 if is_proposed else 1.5
            
            ax.plot(mdata['vehicles'], mdata['elapsed_s'], 
                    color=COLORS[mode], label=LABELS[mode], 
                    linestyle=style, marker=marker, linewidth=lw, markersize=8)
            
            # Highlight timeouts
            timeouts = mdata[mdata['timeout'] == True]
            if not timeouts.empty:
                ax.scatter(timeouts['vehicles'], timeouts['elapsed_s'], 
                           color='white', edgecolors=COLORS[mode], marker='X', s=150, zorder=5, linewidths=1.5)

    ax.set_xlabel('Fleet Size $|\mathcal{V}|$ (Vehicles)')
    ax.set_ylabel('Computation Time (Seconds)')
    ax.set_title(f'Computational Scalability ({peak} Peak)')
    ax.set_xscale('log')
    ax.set_yscale('log') # Log scale for time is crucial
    ax.set_xticks([50, 100, 200, 500, 1000])
    ax.get_xaxis().set_major_formatter(plt.ScalarFormatter())
    
    # Draw a line for the timeout threshold
    ax.axhline(y=21600, color='red', linestyle=':', linewidth=2, label='Timeout (6h)')
    
    handles, labels = ax.get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    ax.legend(by_label.values(), by_label.keys(), loc='lower right')
    
    save_fig(f'Fig7_ComputationTime_{peak}')

plot_time_scalability('AM')

# ---------------------------------------------------------
# Figure 8: Waiting Time Comparison (T1 AM)
# ---------------------------------------------------------
def plot_waiting_time(peak='AM'):
    tier = f'T1_{peak}'
    # Only keep modes that completed (or mostly completed) to be fair, 
    # but B1 wait time is misleading because it serves 13%. We will plot all.
    data = df[df['tier'] == tier].sort_values('avg_waiting', ascending=True)
    # Filter out -1
    data = data[data['avg_waiting'] > 0]
    
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.bar(data['mode'], data['avg_waiting'], 
                  color=[COLORS.get(m, '#000000') for m in data['mode']],
                  edgecolor='black', linewidth=0.5)
    
    for i, bar in enumerate(bars):
        val = bar.get_height()
        sr = data.iloc[i]['service_rate']
        text = f"{val:.0f}s"
        
        fontweight = 'bold' if data.iloc[i]['mode'] == 'SEMI_CENTRALIZED' else 'normal'
        ax.text(bar.get_x() + bar.get_width()/2, val + 2, text, 
                ha='center', va='bottom', fontsize=11, fontweight=fontweight)
        # Add SR underneath to contextualize (low wait time is useless if SR is 13%)
        ax.text(bar.get_x() + bar.get_width()/2, 10, f"SR:\n{sr:.0f}%", 
                ha='center', va='bottom', fontsize=9, color='white', fontweight='bold')
        
    ax.set_ylabel('Average Waiting Time (Seconds)')
    ax.set_title(f'Passenger Waiting Time Comparison — {peak} Peak (V=1000)')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([LABELS.get(m, m) for m in data['mode']], rotation=35, ha='right')
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    
    save_fig(f'Fig8_WaitTime_{peak}')

plot_waiting_time('AM')

# ---------------------------------------------------------
# Figure 9: Pooling Efficiency (VMT/Served)
# ---------------------------------------------------------
def plot_pooling_efficiency(peak='AM'):
    tier = f'T1_{peak}'
    data = df[(df['tier'] == tier) & (df['vmt_per_served'] > 0)].sort_values('vmt_per_served', ascending=True)
    
    if data.empty:
        return
        
    fig, ax = plt.subplots(figsize=(8, 6))
    bars = ax.bar(data['mode'], data['vmt_per_served'], 
                  color=[COLORS.get(m, '#000000') for m in data['mode']],
                  edgecolor='black', linewidth=0.5)
    
    for bar in bars:
        val = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, val + 5, f"{val:.1f}m", 
                ha='center', va='bottom', fontweight='bold', fontsize=12)
        
    ax.set_ylabel('VMT per Served Passenger (Meters/Passenger)')
    ax.set_title(f'Fleet Efficiency (VMT/Served) — {peak} Peak')
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels([LABELS.get(m, m) for m in data['mode']], rotation=15, ha='right')
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    ax.grid(axis='x', visible=False)
    
    # Add annotation for Greedy
    greedy_bar = [b for i, b in enumerate(bars) if data.iloc[i]['mode'] == 'GREEDY']
    if greedy_bar:
        b = greedy_bar[0]
        ax.annotate('No Pooling\n(High Travel)', xy=(b.get_x() + b.get_width()/2, b.get_height()), 
                    xytext=(b.get_x() + b.get_width()/2, b.get_height() + 50),
                    arrowprops=dict(facecolor='black', shrink=0.05, width=1.5, headwidth=6),
                    ha='center', fontweight='bold', color=COLORS['GREEDY'])
        
    save_fig(f'Fig9_Efficiency_{peak}')

plot_pooling_efficiency('AM')

print("Additional figures 7, 8, 9 successfully generated.")
