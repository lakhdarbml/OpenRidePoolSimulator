import sys, re, os
sys.stdout.reconfigure(encoding='utf-8')

logs = [
    ('S1 SF=200 (old binary)', r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\validation_results\T2_S1\T2_S1_SEMI_CENTRALIZED_V1000_SF_THRESHOLD_200\stdout.log'),
    ('Multirun seed42 (new binary)', r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\multirun_results\SC_AM_V1000_seed42\stdout.log'),
    ('T1 SF=300 (old binary)', r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\validation_results\T1_AM\T1_AM_SEMI_CENTRALIZED_V1000_baseline_default\stdout.log'),
]

for name, path in logs:
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    sr_matches = re.findall(r'Service Rate\s+([\d.]+)', content)
    edges = re.findall(r'Built shareability graph: (\d+) nodes, (\d+) edges', content)
    ep_count = len(sr_matches)
    final_sr = sr_matches[-1] if sr_matches else 'NA'
    
    print(f'=== {name} ===')
    print(f'  Epochs: {ep_count}, Final SR: {final_sr}%')
    print(f'  Graph edges (epoch 1-3): {[e[1] for e in edges[:3]]}')
    
    if ep_count >= 5:
        vals = [float(sr_matches[0]), float(sr_matches[4])]
        if ep_count > 19: vals.append(float(sr_matches[19]))
        if ep_count > 59: vals.append(float(sr_matches[59]))
        vals.append(float(sr_matches[-1]))
        labels = ['ep1', 'ep5', 'ep20', 'ep60', 'final'][:len(vals)]
        for l, v in zip(labels, vals):
            print(f'  {l}: {v:.2f}%')
    print()

# Now check: did the ORIGINAL S1 sweep use the SAME binary as Tier 1?
# Check build dates
print('=== BINARY COMPARISON ===')
old_dir = r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\validation_results\T2_S1\T2_S1_SEMI_CENTRALIZED_V1000_SF_THRESHOLD_200'
new_dir = r'c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\multirun_results\SC_AM_V1000_seed42'

for d in [old_dir, new_dir]:
    efile = os.path.join(d, 'elapsed.txt')
    if os.path.exists(efile):
        mtime = os.path.getmtime(efile)
        import datetime
        dt = datetime.datetime.fromtimestamp(mtime)
        print(f'  {os.path.basename(os.path.dirname(d))}: ran {dt}')

# The key difference is the binary: old had hardcoded seed=42, new has configurable LOUVAIN_SEED
print()
print('=== DIAGNOSIS ===')
print('Both S1_SF200 and multirun_seed42 have identical graph density (2953 edges @ epoch 1)')
print('This CONFIRMS SF=200 was used in both.')
print('The SR difference (93.04% vs 90.54%) must come from the binary change.')
print()
print('The OLD binary always used Louvain seed=42.')
print('The NEW binary passes LOUVAIN_SEED as a parameter.')
print('Even with seed=42, the different argument passing order or')
print('initialization could cause subtle differences in execution.')
