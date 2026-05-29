import sys
sys.stdout.reconfigure(encoding='utf-8')

path = r'c:\Users\bmlla\OneDrive\Desktop\mastre\redaction\chapitres\chap3_methodologie.tex'
with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find section boundaries
tier1_start = None  # \subsection{Tier~1 ...}
ablation_start = None  # \subsection{Ablation ...}
tier2_start = None  # \subsection{Tier~2 ...}
tier3_start = None  # \subsection{Tier~3 ...}

for i, line in enumerate(lines):
    if r'\subsection{Tier~1 Mode Comparison' in line:
        tier1_start = i
    elif r'\subsection{Ablation Analysis}' in line:
        ablation_start = i
    elif r'\subsection{Tier~2 Parameter Sensitivity' in line:
        tier2_start = i
    elif r'\subsection{Tier~3 Scalability' in line:
        tier3_start = i

print(f'Tier1: line {tier1_start+1}')
print(f'Ablation: line {ablation_start+1}')
print(f'Tier2: line {tier2_start+1}')
print(f'Tier3: line {tier3_start+1}')

# Current order: [before] [Tier1+Ablation] [Tier2] [Tier3+after]
# New order:     [before] [Tier2] [Tier1+Ablation] [Tier3+after]

before = lines[:tier1_start]
tier1_ablation = lines[tier1_start:tier2_start]
tier2 = lines[tier2_start:tier3_start]
after = lines[tier3_start:]

# Add transition paragraph at end of Tier 2
tier2_modified = list(tier2)  # copy
# Replace Tier 2 heading to reflect new role
for i, line in enumerate(tier2_modified):
    if r'\subsection{Tier~2 Parameter Sensitivity Analysis}' in line:
        tier2_modified[i] = r'\subsection{Parameter Calibration (Tier~2)}' + '\n'
        break

# Add summary paragraph before Tier 1
transition = [
    '\n',
    r'\paragraph{Calibrated defaults.}' + '\n',
    r'Based on the preceding sensitivity analysis, the following parameter values are adopted for all subsequent experiments: $\delta=300$ (near-optimal, within 0.6~pp of the peak at $\delta=200$, and used as the conservative baseline across all modes), $C_{\max}=20$, $C_{\text{target}}=15$, $\Omega=300$~s, and epoch interval $=60$~s. These values simultaneously maximise service rate and maintain acceptable waiting times.' + '\n',
    '\n',
]

# Add intro sentence to Tier 1
tier1_modified = list(tier1_ablation)
for i, line in enumerate(tier1_modified):
    if r'\subsection{Tier~1 Mode Comparison' in line:
        tier1_modified[i] = r'\subsection{Tier~1 Mode Comparison at Full Fleet Scale}' + '\n'
        break

# Assemble
new_lines = before + tier2_modified + transition + tier1_modified + after

with open(path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print(f'\nDone! Moved Tier 2 before Tier 1.')
print(f'Total lines: {len(lines)} -> {len(new_lines)}')
