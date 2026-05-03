import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

# Temporarily use seaborn for prototyping
plt.style.use('seaborn-v0_8-whitegrid')

COLORS = {
    "SEMI_CENTRALIZED":      "#1a5fa8",
    "GEO_GRID":              "#e07b30",
    "CENTRALIZED":           "#c0392b",
    "GREEDY":                "#7f8c8d",
    "ABLATION_NO_ADAPTIVE":  "#5dade2",
    "ABLATION_NO_PHASE3":    "#27ae60",
    "ABLATION_KMEANS":       "#f39c12",
    "SEMI_CENTRALIZED_CTA":  "#8e44ad",
}

LABELS = {
    "SEMI_CENTRALIZED":      "SC (Proposed)",
    "GEO_GRID":              "GEO (B2)",
    "CENTRALIZED":           "Centralized (B1)",
    "GREEDY":                "Greedy (B3)",
    "ABLATION_NO_ADAPTIVE":  "A1: No Adapt",
    "ABLATION_NO_PHASE3":    "A2: No Ph3",
    "ABLATION_KMEANS":       "A3: K-Means",
    "SEMI_CENTRALIZED_CTA":  "CTA",
}

df = pd.read_csv('validation_results/all_results_complete.csv')
df = df[df['service_rate'] > 0].copy()

def pareto_frontier(peak='AM'):
    """Scatter plot: Service Rate vs Wait Time (Top-Left is best)"""
    data = df[df['tier'] == f'T1_{peak}'].copy()
    fig, ax = plt.subplots(figsize=(8, 6))
    
    for _, row in data.iterrows():
        mode = row['mode']
        if pd.isna(row['avg_waiting']) or row['avg_waiting'] < 0:
            continue
            
        ax.scatter(row['avg_waiting'], row['service_rate'], 
                   color=COLORS.get(mode, '#000'), s=300, 
                   edgecolor='black', alpha=0.8, label=LABELS.get(mode, mode))
        
        # Add labels near points
        fontweight = 'bold' if mode == 'SEMI_CENTRALIZED' else 'normal'
        ax.text(row['avg_waiting'] + 5, row['service_rate'], LABELS.get(mode, mode), 
                fontsize=10, fontweight=fontweight, va='center')

    ax.set_xlabel('Average Waiting Time (s) ⟵ Better')
    ax.set_ylabel('Service Rate (%) ⟵ Better')
    ax.set_title(f'Quality of Service Pareto Frontier ({peak} Peak)')
    
    # Invert x axis so top-right is the best
    ax.invert_xaxis()
    ax.grid(True, linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.savefig(f'validation_results/figures/unique_pareto_{peak}.png', dpi=300)

pareto_frontier('AM')

def performance_heatmap(peak='AM'):
    """Normalized heatmap of all metrics"""
    data = df[df['tier'] == f'T1_{peak}'].copy()
    metrics = ['service_rate', 'avg_waiting', 'shared_rate', 'vmt_per_served', 'elapsed_s']
    
    # Filter modes that have valid data
    data = data.dropna(subset=['service_rate']).set_index('mode')
    
    # Normalize (0 to 1, where 1 is best)
    norm_df = pd.DataFrame(index=data.index)
    if 'service_rate' in data: norm_df['SR (Higher=Better)'] = data['service_rate'] / data['service_rate'].max()
    if 'avg_waiting' in data: norm_df['Wait (Lower=Better)'] = 1 - (data['avg_waiting'] / data['avg_waiting'].max())
    if 'shared_rate' in data: norm_df['Shared (Higher=Better)'] = data['shared_rate'] / data['shared_rate'].max()
    if 'vmt_per_served' in data: norm_df['VMT (Lower=Better)'] = 1 - (data['vmt_per_served'] / data['vmt_per_served'].max())
    if 'elapsed_s' in data: norm_df['Time (Lower=Better)'] = 1 - (data['elapsed_s'] / data['elapsed_s'].max())
    
    norm_df = norm_df.fillna(0)
    norm_df.index = [LABELS.get(m, m) for m in norm_df.index]
    
    # Sort by average score
    norm_df['Mean'] = norm_df.mean(axis=1)
    norm_df = norm_df.sort_values('Mean', ascending=False).drop(columns=['Mean'])
    
    plt.figure(figsize=(10, 6))
    sns.heatmap(norm_df, annot=True, cmap='RdYlGn', fmt=".2f", linewidths=.5)
    plt.title(f'Normalized Overall Performance ({peak} Peak)')
    plt.tight_layout()
    plt.savefig(f'validation_results/figures/unique_heatmap_{peak}.png', dpi=300)

performance_heatmap('AM')
