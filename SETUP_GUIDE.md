# OpenRidepoolSimulator — Setup & Execution Guide

> **For**: HP Z8 workstation (32-core Intel Xeon, 16 GB DDR5, Ubuntu Linux)  
> **Target**: Build from source + run 98-experiment validation suite  
> **Estimated setup time**: 15–20 minutes  
> **Estimated run time**: ~1.5 hours (8-way parallel) or ~9.5 hours (sequential)

---

## 1. Project Overview

This is a **ride-pooling simulator** implementing a semi-centralized architecture based on
Alonso-Mora et al. (2017). It compares 8 pipeline modes across service quality, computation
time, and fleet efficiency metrics.

### Architecture

```
data/                  # Input data (Manhattan network + taxi requests)
├── map/
│   ├── nodes.csv      # 4,092 graph nodes with lat/lon
│   ├── edges.csv      # Road network edges
│   └── times.csv      # Precomputed shortest-path travel times (~85 MB)
├── requests/
│   └── requests.csv   # NYC TLC taxi trip records (2013-03-01)
└── vehicles/
    └── vehicles.csv   # Fleet starting positions

headers/               # C++ header files
src/                   # C++ source files (14 .cpp files)
build/                 # Compiled binary (created by make)
```

### 8 Pipeline Modes

| Mode | CLI Name | Description |
|------|----------|-------------|
| B1 | `CENTRALIZED` | Original Alonso-Mora centralized ILP |
| B2 | `GEO_GRID` | Spatial grid decomposition baseline |
| B3 | `GREEDY` | Nearest-vehicle greedy insertion |
| SC | `SEMI_CENTRALIZED` | **Proposed**: Louvain + adaptive + Phase 3 |
| SC+CTA | `SEMI_CENTRALIZED_CTA` | Proposed + CTA pooling |
| A1 | `ABLATION_NO_ADAPTIVE` | Ablation: fixed clustering |
| A2 | `ABLATION_NO_PHASE3` | Ablation: no boundary recovery |
| A3 | `ABLATION_KMEANS` | Ablation: K-Means instead of Louvain |

---

## 2. Prerequisites Installation (Ubuntu 22.04+)

### 2.1 System packages

```bash
sudo apt update
sudo apt install -y build-essential g++ cmake pkg-config \
    libboost-dev git parallel python3 python3-pip
```

### 2.2 Install HiGHS (MIP solver)

HiGHS replaces the original MOSEK solver (open-source).

```bash
# Clone and build HiGHS from source
cd /tmp
git clone https://github.com/ERGO-Code/HiGHS.git
cd HiGHS
mkdir build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local
make -j$(nproc)
sudo make install
sudo ldconfig

# Verify installation
pkg-config --modversion highs
# Should print something like: 1.7.0
```

### 2.3 Python dependencies (for analysis)

```bash
pip3 install pandas matplotlib numpy
```

### 2.4 Verify all dependencies

```bash
cd /path/to/OpenRidepoolSimulator
make -f Makefile.linux check
```

Expected output:
```
  ✓ g++ found
  ✓ pkg-config found
  ✓ HiGHS found (1.7.0)
  ✓ Boost found
  ✓ Data files present
```

---

## 3. Building the Simulator

### Option A: Using Makefile.linux (recommended)

```bash
cd /path/to/OpenRidepoolSimulator

# Build with all available cores
make -f Makefile.linux -j$(nproc)

# Verify the binary
./build/prog --help 2>&1 | head -5
# (will print usage or run with no args)
```

### Option B: Using CMake

```bash
cd /path/to/OpenRidepoolSimulator
mkdir -p build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
make -j$(nproc)

# Binary is at: build/prog
```

### Clean rebuild

```bash
make -f Makefile.linux clean
make -f Makefile.linux -j$(nproc)
```

---

## 4. Quick Smoke Test

Before running the full suite, verify the binary works:

```bash
mkdir -p results_test

# Short test: 3 epochs, 20 vehicles, semi-centralized
./build/prog 4 \
    PIPELINE_MODE SEMI_CENTRALIZED \
    VEHICLE_LIMIT 20 \
    INITIAL_TIME 70000 \
    FINAL_TIME 70300 \
    INTERVAL 60 \
    RTV_TIMELIMIT 1000 \
    MAX_WAITING 300 \
    MAX_DETOUR 600 \
    SF_THRESHOLD 300 \
    CLUSTER_MAX 20 \
    CLUSTER_TARGET 15 \
    RESULTS_DIRECTORY results_test

# Check results
cat results_test/results.log | grep -E "Service Rate|Shared rate|FINAL"

# Expected: Service Rate ~3-5%, simulation completes with FINAL SUMMARY
# Clean up
rm -rf results_test
```

**If this fails**, check:
- `data/map/times.csv` exists (~85 MB)
- `data/requests/requests.csv` exists
- HiGHS library is in LD_LIBRARY_PATH: `export LD_LIBRARY_PATH=/usr/local/lib:$LD_LIBRARY_PATH`

---

## 5. Running the Full Validation Suite

### 5.1 Parallel execution (recommended for 32-core machine)

```bash
chmod +x run_validation.sh

# Full suite: 8 experiments in parallel, 4 threads each = 32 cores
./run_validation.sh --jobs 8

# Or preview what will run first:
./run_validation.sh --dry-run
```

### 5.2 Sequential execution (for precise timing measurements)

```bash
./run_validation.sh --jobs 1
```

### 5.3 Resume after interruption

If the script is interrupted (Ctrl+C, crash, power loss), simply re-run:

```bash
./run_validation.sh --jobs 8
# Completed experiments show [SKIP], resumes from next incomplete run
```

### 5.4 Force re-run a specific experiment

```bash
# Delete its output directory, then re-run
rm -rf validation_results/T1_AM/T1_AM_CENTRALIZED_V200_baseline_default
./run_validation.sh --jobs 8
```

### 5.5 Check progress from another terminal

```bash
cat validation_results/.progress.txt
# Output: 45/98 completed (12 skipped)

# Or count completed runs:
find validation_results -name "results.log" -exec grep -l "FINAL SUMMARY" {} \; | wc -l
```

---

## 6. Analyzing Results

After the validation suite completes:

```bash
cd /path/to/OpenRidepoolSimulator

# Generate console tables + figures
python3 analyze_validation.py

# Generate LaTeX tables for thesis
python3 analyze_validation.py --latex
```

### Output files

```
validation_results/
├── all_results.csv              # Combined metrics (98 rows)
├── T1_AM_results.csv            # Tier 1 morning results
├── T1_PM_results.csv            # Tier 1 evening results
├── T2_S1_results.csv            # SF_THRESHOLD sweep
├── T2_S2_results.csv            # CLUSTER_MAX sweep
├── T2_S3_results.csv            # CLUSTER_TARGET sweep
├── T2_S4_results.csv            # MAX_WAITING sweep
├── T2_S5_results.csv            # INTERVAL sweep
├── T3_AM_results.csv            # Scalability morning
├── T3_PM_results.csv            # Scalability evening
├── figures/                     # matplotlib PNG charts
│   ├── tier1_comparison_AM.png
│   ├── tier1_comparison_PM.png
│   ├── sweep_SF_THRESHOLD.png
│   └── tier3_scalability_AM.png
├── T1_AM/                       # Per-run directories
│   └── T1_AM_SEMI_CENTRALIZED_V200_baseline_default/
│       ├── results.log          # Final summary metrics
│       ├── epoch_metrics.csv    # Per-epoch timing data
│       ├── cluster_times.csv    # Per-cluster Phase 2 solve times
│       └── stdout.log           # Full console output
└── .progress.txt                # Resume progress tracker
```

---

## 7. CLI Reference

### Simulator binary

```
./build/prog <threads> [KEY VALUE]...
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `threads` (positional) | int | — | Number of threads for RTV graph construction |
| `PIPELINE_MODE` | string | — | One of: CENTRALIZED, SEMI_CENTRALIZED, etc. |
| `VEHICLE_LIMIT` | int | — | Fleet size |
| `INITIAL_TIME` | int | — | Start time (HHMMSS format, e.g., 70000 = 07:00) |
| `FINAL_TIME` | int | — | End time (HHMMSS format, e.g., 73000 = 07:30) |
| `INTERVAL` | int | 60 | Epoch length in seconds |
| `RTV_TIMELIMIT` | int | 1000 | RTV construction timeout (ms), 0 = unlimited |
| `MAX_WAITING` | int | 300 | Maximum passenger waiting time (s) |
| `MAX_DETOUR` | int | 600 | Maximum in-vehicle detour (s) |
| `SF_THRESHOLD` | int | 300 | Shareability filter distance threshold |
| `CLUSTER_MAX` | int | 20 | Maximum nodes per Louvain cluster |
| `CLUSTER_TARGET` | int | 15 | Target nodes per cluster |
| `EMA_ALPHA` | float | 0.5 | Adaptive clustering EMA weight |
| `RESULTS_DIRECTORY` | string | `results` | Output directory path |

### Examples

```bash
# Centralized baseline, 200 vehicles, morning peak
./build/prog 4 PIPELINE_MODE CENTRALIZED VEHICLE_LIMIT 200 \
    INITIAL_TIME 70000 FINAL_TIME 73000 RESULTS_DIRECTORY results_B1

# Semi-centralized with custom clustering
./build/prog 4 PIPELINE_MODE SEMI_CENTRALIZED VEHICLE_LIMIT 200 \
    INITIAL_TIME 70000 FINAL_TIME 73000 \
    SF_THRESHOLD 400 CLUSTER_MAX 25 RESULTS_DIRECTORY results_SC
```

---

## 8. Troubleshooting

### HiGHS not found during build

```bash
# If pkg-config can't find HiGHS:
export PKG_CONFIG_PATH=/usr/local/lib/pkgconfig:$PKG_CONFIG_PATH

# Or if installed to a custom path:
export LD_LIBRARY_PATH=/usr/local/lib:$LD_LIBRARY_PATH
```

### Crash: "Help! I was not included!"

This was a known bug in decomposed modes (Louvain re-clustering). It has been **fixed** in the
current codebase. If you see this error, ensure you have the latest `main.cpp` with the
orphaned-request fix (lines 320–350).

### Out of memory

Each experiment uses ~300 MB. With 8 parallel jobs = ~2.4 GB total.
16 GB RAM is more than sufficient.

### GNU parallel not available

```bash
sudo apt install parallel
# First-time run may ask to cite; accept with:
parallel --citation
```

### Permission denied on run_validation.sh

```bash
chmod +x run_validation.sh
```

---

## 9. Experiment Tiers (98 total)

| Tier | Purpose | Configs | Runs | ~Time (8-way) |
|------|---------|---------|------|---------------|
| T1 | Mode comparison (default params) | 8 modes × 2 windows | 16 | ~15 min |
| T2-S1 | SF_THRESHOLD sweep | 5 × 2 modes | 10 | ~10 min |
| T2-S2 | CLUSTER_MAX sweep | 5 × 2 modes | 10 | ~10 min |
| T2-S3 | CLUSTER_TARGET sweep | 5 × 1 mode | 5 | ~5 min |
| T2-S4 | MAX_WAITING sweep | 5 × 3 modes | 15 | ~15 min |
| T2-S5 | INTERVAL sweep | 5 × 1 mode | 5 | ~5 min |
| T3 | Scalability (fleet size) | varied × 2 windows | 36 | ~30 min |
| **Total** | | | **98** | **~1.5h** |

---

## 10. Quick Start Checklist

```
□ 1. Copy project to workstation:  scp -r OpenRidepoolSimulator user@z8:/path/
□ 2. Install dependencies:         sudo apt install build-essential g++ cmake pkg-config libboost-dev git parallel python3 python3-pip
□ 3. Install HiGHS:                (see section 2.2)
□ 4. Install Python deps:          pip3 install pandas matplotlib numpy
□ 5. Verify dependencies:          make -f Makefile.linux check
□ 6. Build:                        make -f Makefile.linux -j$(nproc)
□ 7. Smoke test:                   (see section 4)
□ 8. Run validation suite:         ./run_validation.sh --jobs 8
□ 9. Analyze results:              python3 analyze_validation.py --latex
□ 10. Copy results back:           scp -r user@z8:/path/validation_results ./
```
