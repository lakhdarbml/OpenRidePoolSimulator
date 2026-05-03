# Semi-Centralized Ride-Sharing Simulator — Full Technical Report

> **Project**: OpenRidepoolSimulator — Extended for Semi-Centralized Architecture  
> **Author**: Master Thesis Implementation  
> **Date**: April 2026 (updated: V=1000 full-fleet benchmark)  
> **Platform**: Linux (HP Z8 G5 Workstation) + Windows (MSYS2/MinGW), C++17, HiGHS 1.8.0

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Dataset Description](#2-dataset-description)
3. [Architecture & Code Structure](#3-architecture--code-structure)
4. [File-by-File Code Documentation](#4-file-by-file-code-documentation)
5. [Pipeline Modes (8 Configurations)](#5-pipeline-modes-8-configurations)
6. [Complete Parameter Reference](#6-complete-parameter-reference)
7. [Sensible Parameters Per Configuration](#7-sensible-parameters-per-configuration)
8. [Build & Run Instructions](#8-build--run-instructions)
9. [Experiment Design Guide](#9-experiment-design-guide)

---

## 1. Project Overview

### Research Question

> *Can shareability-aware graph decomposition approximate centralized ride-pooling assignment quality while dramatically reducing computation time, enabling real-time operation at city scale?*

### Main Contribution

This thesis proposes a **3-phase semi-centralized architecture** that decomposes the city-scale ride-pooling problem into smaller, independently solvable sub-problems using Louvain community detection on a shareability graph. The approach is evaluated against the centralized optimal baseline (Alonso-Mora et al., 2017) and multiple ablation variants to isolate the contribution of each architectural component.

### Expected Thesis Claims

1. The proposed decomposition produces clusters of semantically related requests (shared travel patterns), unlike geographic decomposition
2. Per-cluster ILP matching achieves comparable service quality to global ILP at a fraction of the computation cost
3. Phase 3 conflict resolution recovers a measurable portion of cross-cluster boundary losses
4. The architecture scales to fleet sizes where centralized matching becomes impractical

This simulator implements the architecture and compares it against centralized baselines and ablation variants.

### Core Pipeline

```
Input: Active Requests R(t), Active Vehicles V(t)
                    │
      ┌─────────────┼──────────────┐
      ▼             ▼              ▼
  [B1: Central]  [B3: Greedy]  [3-Phase Pipeline]
      │             │              │
      │             │     ┌────────┼────────┐
      │             │     ▼        ▼        ▼
      │             │   Phase 1  Phase 2  Phase 3
      │             │   Decomp.  Matching  Conflict
      │             │     │        │        │
      └─────────────┼────┘────────┘────────┘
                    ▼
              Rebalancing → Vehicle Simulation → Output Metrics
```

### Key Contribution

The proposed approach achieves **dominant performance at full fleet scale** (V=1000, the real dataset size of 998 vehicles). Key results (April 2026, V=1000, 2-hour windows):

| Mode | SR% AM | SR% PM | Wait AM | Elapsed AM |
|------|--------|--------|---------|------------|
| **Proposed (SC)** | **92.9%** | **72.9%** | 155.3s | **15,438s** |
| GEO_GRID (B2) | 75.1% | 73.9% | 153.9s | 21,600s ⏰ |
| B1 Centralized | 13.9% | 4.4% | 53.6s | 21,600s ⏰ |
| Greedy (B3) | 30.3% | 21.1% | 61.4s | 12,193s |

At V=1000, SC achieves **92.9% SR** — beating GEO_GRID by **+17.8pp** in AM while being the only decomposed mode to complete within the 6h timeout. B1 collapses to 13.9% AM / 4.4% PM, proving SC's scalability advantage. In PM, SC trails GEO_GRID by only 1pp (72.9% vs 73.9%) but is **4.6× faster** (4,680s vs 21,600s).

The proposed approach achieves this by:
1. Partitioning requests using Louvain community detection on a shareability graph
2. Solving small ILP sub-problems per cluster in parallel
3. Recovering boundary assignments via a conflict resolution mini-ILP

---

## 2. Dataset Description

### 2.1 Source

The dataset is derived from the **New York City Taxi and Limousine Commission (TLC)** trip records, preprocessed by Zalesak (2025) and Alonso-Mora et al. (2017). It represents one full day of taxi demand in Manhattan.

### 2.2 Data Files

| File | Path | Size | Records | Description |
|------|------|------|---------|-------------|
| **Road Network Nodes** | `data/map/nodes.csv` | 124 KB | **4,411 nodes** | Intersection coordinates in Manhattan |
| **Road Network Edges** | `data/map/edges.csv` | 127 KB | **9,625 edges** | Directed road segments |
| **Travel Times** | `data/map/times.csv` | 84.8 MB | **4,411 × 4,411** | Pre-computed shortest travel times (seconds) between all node pairs |
| **Trip Requests** | `data/requests/requests.csv` | 26.7 MB | **391,286 requests** | Full day of taxi trip requests |
| **Vehicle Fleet** | `data/vehicles/vehicles.csv` | 42 KB | **1,000 vehicles** | Initial vehicle positions and capacities |

### 2.3 File Formats

#### `vehicles.csv` — Vehicle Fleet

```
driver_id, starting_node, latitude, longitude, start_time, capacity
```

| Field | Type | Description |
|-------|------|-------------|
| `driver_id` | int | Unique vehicle identifier |
| `starting_node` | int | Initial road network node (1-indexed) |
| `latitude` | float | Initial GPS latitude |
| `longitude` | float | Initial GPS longitude |
| `start_time` | string | Service start time |
| `capacity` | int | Maximum passenger capacity (typically 4) |

> [!NOTE]
> Nodes in the CSV are **1-indexed**; the simulator converts to 0-indexed internally (`node - 1`).

#### `requests.csv` — Trip Requests

```
request_id, origin_node, origin_lon, origin_lat, dest_node, dest_lon, dest_lat, requested_time
```

| Field | Type | Description |
|-------|------|-------------|
| `request_id` | int | Unique request identifier |
| `origin_node` | int | Pickup road network node (1-indexed) |
| `origin_longitude` | float | Pickup GPS longitude |
| `origin_latitude` | float | Pickup GPS latitude |
| `destination_node` | int | Dropoff road network node (1-indexed) |
| `destination_longitude` | float | Dropoff GPS longitude |
| `destination_latitude` | float | Dropoff GPS latitude |
| `requested_time` | string | Request time in `HHMMSS` format (e.g., `70000` = 7:00:00 AM) |

**Derived fields computed at load time:**

| Field | Formula | Description |
|-------|---------|-------------|
| `latest_boarding` | `entry_time + MAX_WAITING` | Last acceptable pickup time |
| `latest_alighting` | `entry_time + MAX_DETOUR + τ(origin, destination)` | Last acceptable dropoff time |
| `ideal_traveltime` | `τ(origin, destination)` | Direct shortest-path travel time |

#### `times.csv` — Pre-computed Travel Time Matrix

A **4,411 × 4,411** matrix where entry `(i, j)` gives the shortest travel time in seconds from node `i` to node `j`. Loaded as a flat CSV with comma-separated values, one row per origin node.

#### `edges.csv` — Road Network Edges

```
origin_node, destination_node, travel_time
```

Each row defines a directed road segment with its travel time in seconds.

### 2.4 Temporal Distribution

The dataset spans a full 24-hour period (`000000` to `240000` in `HHMMSS` format). Key time windows:

| Period | Time Range | Approx. Requests/Hour | Character |
|--------|-----------|----------------------|-----------|
| Night | 00:00–06:00 | ~5,000 | Low demand |
| Morning Peak | 07:00–10:00 | ~20,000 | High demand, commuter patterns |
| Midday | 11:00–15:00 | ~15,000 | Moderate demand |
| Evening Peak | 17:00–20:00 | ~25,000 | Highest demand |
| Night | 21:00–24:00 | ~10,000 | Declining |

> [!TIP]
> For quick experiments, use `INITIAL_TIME 70000 FINAL_TIME 73000` (7:00–7:30 AM morning peak). For full comparison, use `INITIAL_TIME 70000 FINAL_TIME 100000` (7:00–10:00 AM, 3-hour window).

---

## 3. Architecture & Code Structure

### 3.1 Directory Layout

```
OpenRidepoolSimulator/
├── CMakeLists.txt                    # Cross-platform build system
├── run_experiments.ps1               # Experiment runner script
├── data/                             # Dataset (NYC taxi)
│   ├── map/                          # Road network
│   │   ├── nodes.csv                 # 4,411 intersections
│   │   ├── edges.csv                 # 9,625 road segments
│   │   └── times.csv                 # 4,411² travel time matrix
│   ├── requests/
│   │   └── requests.csv              # 391,286 trip requests
│   └── vehicles/
│       └── vehicles.csv              # 1,000 vehicles
├── headers/                          # Header files
│   ├── algorithms/
│   │   ├── ilp_common.hpp            # ILP assignment interface
│   │   └── ilp_full.hpp              # Full RTV-graph + ILP (Alonso-Mora)
│   ├── baselines.hpp          [NEW]  # B2/B3/A3 baseline algorithms
│   ├── buffer.hpp                    # Request buffer management
│   ├── cluster.hpp            [NEW]  # Cluster data structure
│   ├── conflict_resolution.hpp[NEW]  # Phase 3 API
│   ├── cta.hpp                [NEW]  # Carpooling Tree Algorithm
│   ├── csvreader.hpp                 # Data file loading
│   ├── formatting.hpp                # Output formatting
│   ├── generator.hpp                 # Trip generation pipeline
│   ├── network.hpp                   # Road network + travel times
│   ├── rebalance.hpp          [MOD]  # Vehicle rebalancing (+ cluster-aware)
│   ├── request.hpp                   # Request data model
│   ├── routeplanner.hpp              # Route feasibility checker
│   ├── settings.hpp           [MOD]  # Global configuration
│   ├── shareability.hpp       [NEW]  # Phase 1 Louvain decomposition
│   ├── simulator.hpp                 # Vehicle movement simulation
│   ├── threads.hpp            [NEW]  # C++ thread pool
│   ├── trip.hpp                      # Trip data model
│   └── vehicle.hpp                   # Vehicle data model
├── src/                              # Implementation files
│   ├── algorithms/
│   │   ├── ilp_common.cpp     [MOD]  # MOSEK → HiGHS ILP solver
│   │   └── ilp_full.cpp              # Alonso-Mora RTV-graph + ILP
│   ├── baselines.cpp          [NEW]  # Geographic grid, K-means, greedy
│   ├── buffer.cpp                    # Request buffering logic
│   ├── conflict_resolution.cpp[NEW]  # Phase 3 boundary resolution
│   ├── cta.cpp                [NEW]  # CTA DFS enumeration
│   ├── csvreader.cpp                 # CSV parser
│   ├── formatting.cpp                # Console output
│   ├── generator.cpp                 # Trip assignment orchestrator
│   ├── main.cpp               [MOD]  # Main simulation loop (8-mode switch)
│   ├── network.cpp                   # Road network loader
│   ├── rebalance.cpp          [MOD]  # LP rebalancing + cluster-aware
│   ├── routeplanner.cpp              # Route cost computation
│   ├── settings.cpp           [MOD]  # CLI argument parsing
│   ├── simulator.cpp                 # Vehicle movement engine
│   └── vehicle.cpp                   # Vehicle state management
└── build/                            # Build output directory
    └── prog.exe                      # Compiled simulator
```

### 3.2 System Flow Diagram

```
┌────────────────────────────────────────────────────────────────┐
│                     SIMULATION LOOP                            │
│                                                                │
│  for each epoch t ∈ [INITIAL_TIME, FINAL_TIME] step INTERVAL: │
│                                                                │
│    1. Buffer Update — load new requests arriving in [t, t+Δt]  │
│                                                                │
│    2. Pipeline Mode Switch ─────────────────────────────┐      │
│       │                                                 │      │
│       ├─ CENTRALIZED (B1)                               │      │
│       │   └─ Full RTV-graph → Global ILP                │      │
│       │                                                 │      │
│       ├─ GREEDY (B3)                                    │      │
│       │   └─ Nearest-vehicle insertion                  │      │
│       │                                                 │      │
│       └─ 3-PHASE (all other modes)                      │      │
│           ├─ Phase 1: Decompose → clusters              │      │
│           ├─ Phase 2: Per-cluster ILP or CTA            │      │
│           └─ Phase 3: Conflict resolution               │      │
│                                                         │      │
│    3. Rebalancing — dispatch idle vehicles               │      │
│       ├─ Global LP (centralized/greedy modes)           │      │
│       └─ Cluster-aware (decomposed modes)               │      │
│                                                         │      │
│    4. Vehicle Simulation — move vehicles, update states  │      │
│                                                         │      │
│    5. Results Recording — metrics, logs, statistics      │      │
└────────────────────────────────────────────────────────────────┘
```

---

## 4. File-by-File Code Documentation

### 4.1 Core Simulation

#### `main.cpp` — Main Simulation Loop (~580 lines)
The central orchestrator. Contains the epoch loop that:
- Loads requests into the buffer at each time step
- Dispatches to one of 8 pipeline modes via a switch statement
- Runs rebalancing (global or cluster-aware)
- Simulates vehicle movement
- Records per-epoch and aggregate metrics

**Key functions:**
- `main()` — argument parsing, network/vehicle/request loading, simulation loop

#### `settings.hpp / settings.cpp` — Global Configuration (~220 lines)
Declares all configurable parameters as global `extern` variables. Parses command-line arguments as key-value pairs.

**Parsing format:** `prog.exe <threads> KEY1 VALUE1 KEY2 VALUE2 ...`

#### `simulator.cpp` — Vehicle Movement Engine (~310 lines)
Simulates physical vehicle movement along routes. For each assigned trip, advances the vehicle along its planned stops, picking up and dropping off passengers.

**Key function:** `move_vehicle(Vehicle&, Trip&, Network&, int time)`

#### `buffer.cpp` — Request Buffer (~60 lines)
Manages the sliding window of active requests. At each epoch, removes expired requests and adds newly arrived ones.

#### `network.cpp` — Road Network (~110 lines)
Loads the road graph from `edges.csv` and the pre-computed travel time matrix from `times.csv`.

**Key methods:**
- `get_time(origin, destination)` — O(1) lookup from pre-computed matrix
- `get_vehicle_time(vehicle, node)` — travel time from vehicle's current position

### 4.2 Phase 1: Decomposition

#### `shareability.hpp / shareability.cpp` — Louvain Decomposition (~420 lines)

Implements the full Phase 1 pipeline:

| Function | Description |
|----------|-------------|
| `compute_sf(r1, r2, network, max_detour)` | Computes the Shareability Function across 4 routing states (2 pickup orderings × 2 dropoff orderings) |
| `build_graph(requests, network, config, max_detour)` | Builds weighted shareability graph with temporal pre-filtering |
| `louvain_partition(num_nodes, edges)` | Weighted Louvain community detection (modularity maximization) |
| `enforce_size_constraints(clusters, cluster_max)` | Geographic bisection for oversized clusters |
| `assign_vehicles(clusters, vehicles, network)` | Nearest-centroid vehicle-to-cluster assignment |
| `compute_adaptive_epochs(clusters, config)` | EMA-smoothed adaptive epoch computation: Δt_k = clip(C_target / λ_k, Δt_min, Δt_max) |
| `decompose(requests, vehicles, network, config, max_detour)` | Full pipeline: graph → Louvain → size enforcement → vehicle assignment → epochs |

**Shareability Function (SF)** evaluates 4 routing states (2 pickup orderings × 2 dropoff orderings):
1. `o₁ → o₂ → d₁ → d₂` (pick r1 first, drop r1 first)
2. `o₁ → o₂ → d₂ → d₁` (pick r1 first, drop r2 first)
3. `o₂ → o₁ → d₁ → d₂` (pick r2 first, drop r1 first)
4. `o₂ → o₁ → d₂ → d₁` (pick r2 first, drop r2 first)

Returns `min(feasible states)` of max per-passenger detour, or `+∞` if none feasible.

#### `cluster.hpp` — Cluster Data Structure (~28 lines)

```cpp
struct Cluster {
    int id;
    std::vector<Request*> requests;
    std::vector<Vehicle*> vehicles;
    double arrival_rate = 0.0;     // EMA-smoothed λ_k
    double adaptive_epoch = 60.0;  // Δt_k (seconds)
};
```

### 4.3 Phase 2: Intra-Cluster Matching

#### `algorithms/ilp_full.cpp` — Alonso-Mora RTV Framework (~530 lines)

The original centralized matching algorithm. Builds a Request-Trip-Vehicle graph by enumerating feasible multi-passenger combinations, then solves an ILP for optimal assignment.

**Key functions:**
- `make_rtvgraph()` — threaded RTV-graph construction with clique expansion
- `assignment()` — full pipeline: RV edges → RR edges → RTV graph → ILP

#### `algorithms/ilp_common.cpp` — HiGHS ILP Solver (~180 lines)

Formulates and solves the assignment ILP using HiGHS 1.8.0:

```
min  Σ c_{i,j} × ε_{i,j}  +  Σ c_ko × χ_k

s.t. Σ_i ε_{i,j} ≤ 1     ∀ vehicles j    (each vehicle → ≤1 trip)
     Σ_{i,j} ε_{i,j} + χ_k = 1  ∀ requests k  (served or unserved)
```

Where `c_ko = 10,000,000` (penalty for unserved requests).

#### `cta.hpp / cta.cpp` — Carpooling Tree Algorithm (~460 lines)

Alternative Phase 2 based on Wang & Du (2022):

| Function | Description |
|----------|-------------|
| `build_solution_space(requests, network, ...)` | Constructs compressed G(N*, E*) with 2N nodes and 4-type directed edges |
| `enumerate_trips(requests, nodes, adj, capacity, time_limit)` | DFS enumeration with 3-condition pruning (C1: capacity, C2: time window, C3: precedence) |
| `cta_assignment(cluster, network, time, ...)` | Full CTA pipeline: G(N*,E*) → DFS → ILP/Greedy assignment |

**Self-edge** `o_i → d_i` (solo trip) is always added unconditionally for each request.

**4 inter-request edge types in G(N*, E*):**
1. **Origin → Origin** (`o_i → o_j`): Sequential pickup feasibility
2. **Dest → Dest** (`d_i → d_j`): Sequential dropoff feasibility  
3. **Origin → Dest** (`o_i → d_j`): Cross-request pickup-to-dropoff
4. **Dest → Origin** (`d_i → o_j`): Sequential service (finish one, start another)

**CTA timeout behavior:** When the 3-second time limit expires, the DFS returns all trips found so far (partial results). No clusters are silently dropped.

### 4.4 Phase 3: Conflict Resolution

#### `conflict_resolution.hpp / conflict_resolution.cpp` (~180 lines)

| Function | Description |
|----------|-------------|
| `identify_boundary_requests(clusters, assignments, network, max_waiting)` | Identifies requests satisfying 3 boundary conditions |
| `gc_resolve(boundary, idle_vehicles, network, time, max_waiting, max_detour)` | Solves a mini-ILP over boundary requests and idle vehicles |
| `update_demand_forecast(clusters, ema_alpha)` | Updates per-cluster arrival rate using EMA |

**Boundary request conditions (OR logic — any ONE sufficient):**
1. Request is unserved after Phase 2
2. Request is served by a vehicle belonging to a different cluster (cross-cluster assignment)
3. Request is at risk of expiring (remaining time < 1/3 of MAX_WAITING)

### 4.5 Baselines & Ablations

#### `baselines.hpp / baselines.cpp` (~320 lines)

| Function | Mode | Description |
|----------|------|-------------|
| `geographic_grid(requests, vehicles, network, config)` | B2 | Fixed 4×4 lat/lon grid covering the bounding box (16 cells, reproducible across epochs) |
| `kmeans_clustering(requests, vehicles, network, config)` | A3 | K-Means++ initialization + Lloyd's iterations, cluster size enforcement |
| `greedy_insertion(requests, vehicles, network, time, max_waiting, max_detour)` | B3 | Nearest-vehicle matching, single-request trips only (no pooling) |

### 4.6 Rebalancing

#### `rebalance.cpp` — Vehicle Rebalancing (~520 lines)

| Function | Description |
|----------|-------------|
| `make_rebalance(...)` | **Global LP rebalancing** — Solves a bipartite matching LP (HiGHS) to assign idle vehicles to unserved request origins |
| `make_cluster_rebalance(...)` | **Cluster-aware rebalancing** — (1) Intra-cluster greedy matching, (2) Cross-cluster dispatch to high-demand centroids weighted by `arrival_rate × unserved_count` |

### 4.7 Support Files

| File | Lines | Purpose |
|------|-------|---------|
| `routeplanner.cpp` | ~560 | Route feasibility checking, cost computation for multi-stop trips |
| `generator.cpp` | ~100 | Orchestrates trip generation pipeline |
| `vehicle.cpp` | ~50 | Vehicle state management (position, passengers, rebalance target) |
| `csvreader.cpp` | ~140 | CSV file parsing for vehicles and requests |
| `formatting.cpp` | ~70 | Console output with color coding and timestamps |
| `threads.hpp` | ~85 | C++ `std::thread` pool (replaces original C pthreads) |

---

## 5. Pipeline Modes (8 Configurations)

### 5.1 Mode Summary

| CLI Value | Label | Phase 1 | Phase 2 | Phase 3 | Rebalance | Use Case |
|-----------|-------|---------|---------|---------|-----------|----------|
| `CENTRALIZED` | B1 | — | Full RTV + Global ILP | — | Global LP | Baseline (Alonso-Mora 2017) |
| `SEMI_CENTRALIZED` | **Proposed** | Louvain | Per-cluster ILP | GC ILP | Cluster-aware | Main experimental configuration |
| `SEMI_CENTRALIZED_CTA` | Proposed+CTA | Louvain | **CTA DFS** | GC ILP | Cluster-aware | CTA variant for deeper pooling |
| `GEO_GRID` | B2 | Geographic Grid | Per-cluster ILP | GC ILP | Cluster-aware | Spatial decomposition baseline |
| `GREEDY` | B3 | — | Nearest-vehicle | — | Global LP | Cheapest heuristic baseline |
| `ABLATION_NO_ADAPTIVE` | A1 | Louvain (fixed Δt) | Per-cluster ILP | GC ILP | Cluster-aware | Tests value of adaptive epochs |
| `ABLATION_NO_PHASE3` | A2 | Louvain | Per-cluster ILP | **Skipped** | Cluster-aware | Tests value of conflict resolution |
| `ABLATION_KMEANS` | A3 | K-Means++ | Per-cluster ILP | GC ILP | Cluster-aware | Tests Louvain vs K-Means |

### 5.2 Mode Details

#### B1: CENTRALIZED
The original Alonso-Mora (2017) algorithm. Builds a global RTV-graph considering all vehicles and requests simultaneously. Produces optimal assignments but runtime grows rapidly with fleet and request count due to combinatorial trip enumeration and ILP solving.

**Strength**: Optimal quality when given unlimited compute time  
**Weakness**: Completely non-viable at V=1000 — SR collapses to **13.9% AM / 4.4% PM** (timeout at 6h). At V=500 with `RTV_TIMELIMIT=1000ms`, SR is only 14.8% AM. **Critical fragility**: B1 collapses (SR→0%) when `MAX_WAITING > 300s` due to combinatorial explosion in the RTV graph.

#### Proposed: SEMI_CENTRALIZED
The main contribution. Uses Louvain community detection on the shareability graph to partition requests into clusters of 10–20 requests, then runs independent ILP sub-problems per cluster.

**Strength**: Dominant at full fleet scale — **92.9% SR at V=1000 AM** (+17.8pp vs GEO_GRID, +79pp vs B1). 4.6× faster than GEO_GRID in PM. Robust under parameter stress (stable across all MAX_WAITING values). Scalability crossover at V≈500 where SC overtakes all baselines.  
**Weakness**: At V≤500, raw SR is 2–3pp below GEO_GRID due to geographically dispersed clusters. Phase 3 has marginal impact (~0.3pp). K-Means (A3) slightly outperforms Louvain by ~1.4pp at V=1000 in waiting time (but not SR).

#### Proposed+CTA: SEMI_CENTRALIZED_CTA
Same decomposition as SEMI_CENTRALIZED but uses the Carpooling Tree Algorithm for trip enumeration. CTA operates on a compressed 2N-node graph instead of the full road network.

**Strength**: Potentially deeper pooling (finds more multi-passenger combinations)  
**Weakness**: Slower for large clusters (exponential DFS tree depth)

#### B2: GEO_GRID
Simplest decomposition. Divides the city into a fixed **4×4 grid** over the bounding box. No shareability awareness. Grid dimensions are fixed across epochs for reproducibility.

**Strength**: Fast decomposition, deterministic, geographic compactness reduces pickup travel  
**Weakness**: Groups unrelated requests (different destinations). Despite this, achieves higher raw SR than Louvain at V≤500 due to compact vehicle-cluster assignment. SR=57.3% AM, 50.5% PM at V=500 — but with 48s/passenger more waiting time than SC.

#### B3: GREEDY
No pooling at all. Each vehicle picks up the nearest unserved request. No RTV-graph, no ILP.

**Strength**: Fastest possible (6.8s for 100 vehicles)  
**Weakness**: No ride-sharing, worst service quality

#### A1: ABLATION_NO_ADAPTIVE
Same as SEMI_CENTRALIZED but with fixed epoch length (= `INTERVAL`). Tests whether adaptive epoch sizing improves performance.

#### A2: ABLATION_NO_PHASE3
Same as SEMI_CENTRALIZED but Phase 3 conflict resolution is skipped. Tests whether boundary recovery improves overall service rate.

#### A3: ABLATION_KMEANS
Uses K-Means++ clustering on geographic coordinates instead of Louvain on the shareability graph. Tests whether shareability-aware decomposition outperforms coordinate-based decomposition.

> [!NOTE]
> **April 2026 finding (V=1000)**: Louvain (SC=92.9% AM) outperforms K-Means (91.5% AM) by +1.4pp at full fleet scale. K-Means is faster (9,201s vs 15,438s) due to simpler clustering. At V=500, K-Means had a slight +1.3pp SR advantage, but the crossover occurs at V≈800. The Louvain advantage materializes at scale where shareability-coherent clusters produce more stable decompositions.

---

## 6. Complete Parameter Reference

### 6.1 Core Simulation Parameters

| Parameter | CLI Key | Type | Default | Range | Description |
|-----------|---------|------|---------|-------|-------------|
| Thread count | *(1st arg)* | int | — | 1–16 | Number of CPU threads for RTV-graph construction |
| Vehicle limit | `VEHICLE_LIMIT` | int | 1000 | 1–1000 | Maximum number of vehicles to load from CSV |
| Start time | `INITIAL_TIME` | int | 0 | 0–240000 | Simulation start in HHMMSS format |
| End time | `FINAL_TIME` | int | 240000 | 0–240000 | Simulation end in HHMMSS format |
| Epoch interval | `INTERVAL` | int | 120 | 10–300 | Decision epoch length in seconds (optimal: 120s at V=1000) |
| Max waiting | `MAX_WAITING` | int | 300 | 120–600 | Maximum passenger pickup wait (seconds) |
| Max detour | `MAX_DETOUR` | int | 600 | 300–1200 | Maximum total trip delay (seconds) |
| Car capacity | `CARSIZE` | int | 4 | 1–10 | Vehicle passenger capacity |
| RTV time limit | `RTV_TIMELIMIT` | int | 0 | 0–5000 | Per-vehicle RTV-graph build timeout (ms). 0 = unlimited |
| Pipeline mode | `PIPELINE_MODE` | string | `CENTRALIZED` | See §5 | Which algorithm pipeline to run |
| Results dir | `RESULTS_DIRECTORY` | string | `results` | any path | Output directory for results files |
| Data root | `DATAROOT` | string | `data` | any path | Root directory for input data files |

### 6.2 Phase 1 Parameters (Decomposition)

| Parameter | CLI Key | Type | Default | Range | Description |
|-----------|---------|------|---------|-------|-------------|
| SF threshold | `SF_THRESHOLD` | float | 100.0 | 100–600 | δ: Maximum shareability function value for edge creation. **Optimal: 100** (93.8% SR) |
| Cluster max | `CLUSTER_MAX` | int | 20 | 10–30 | C_max: Maximum requests per cluster before bisection. **Optimal: 20** (91.6% SR; CM=30 times out at V=1000) |
| Cluster target | `CLUSTER_TARGET` | int | 15 | 5–30 | C_target: Target cluster size for adaptive epoch computation. Minimal impact (~2pp range) |
| Epoch min | `EPOCH_MIN` | float | 10.0 | 5–30 | Δt_min: Minimum adaptive epoch duration (seconds) |
| Epoch max | `EPOCH_MAX` | float | 120.0 | 30–300 | Δt_max: Maximum adaptive epoch duration (seconds) |
| EMA alpha | `EMA_ALPHA` | float | 0.5 | 0.1–0.9 | λ_k smoothing factor for arrival rate estimation |
| Temporal window | `TEMPORAL_WINDOW` | float | 600.0 | 300–1200 | Pre-filter: maximum |entry_time difference| for SF computation |
| Cluster rebalance | `USE_CLUSTER_REBALANCE` | bool | true | true/false | Use cluster-aware rebalancing for decomposed modes |

### 6.3 Compile-Time Constants

| Constant | Value | File | Description |
|----------|-------|------|-------------|
| `MISS_COST` | 10,000,000 | `settings.hpp` | ILP penalty for unserved requests |
| `RMT_REWARD` | 100.0 | `settings.hpp` | Reward coefficient for alternative RMT objective (legacy; only active when `ASSIGNMENT_OBJECTIVE=AO_RMT`, default is `AO_SERVICERATE`) |
| `PRUNING_RV_K` | 0 | `settings.hpp` | K-nearest vehicle pruning (0 = disabled) |
| `PRUNING_RR_K` | 0 | `settings.hpp` | K-nearest request pruning (0 = disabled) |

---

## 7. Sensible Parameters Per Configuration

### 7.1 B1: CENTRALIZED

```powershell
.\build\prog.exe 4 PIPELINE_MODE CENTRALIZED VEHICLE_LIMIT 100 ^
    INITIAL_TIME 70000 FINAL_TIME 73000 INTERVAL 60 ^
    MAX_WAITING 300 MAX_DETOUR 600 RTV_TIMELIMIT 1000
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| `VEHICLE_LIMIT` | ≤200 | **HIGH** | Computation time scales O(V×R²). Above 200 becomes impractical |
| `INTERVAL` | 30–60 | Medium | Shorter = more frequent but smaller problems |
| `RTV_TIMELIMIT` | 1000–2000 | **HIGH** | Critical for limiting per-vehicle RTV build time |
| `MAX_WAITING` | 300 | Low | Standard 5-minute wait |
| `MAX_DETOUR` | 600 | Low | Standard 10-minute max delay |

> [!WARNING]
> CENTRALIZED with >200 vehicles and >30 min windows can take **hours**. Use `RTV_TIMELIMIT 1000` to cap per-vehicle computation.

### 7.2 SEMI_CENTRALIZED (Proposed)

```powershell
.\build\prog.exe 4 PIPELINE_MODE SEMI_CENTRALIZED VEHICLE_LIMIT 1000 ^
    INITIAL_TIME 70000 FINAL_TIME 90000 INTERVAL 120 ^
    MAX_WAITING 300 MAX_DETOUR 600 RTV_TIMELIMIT 1000 ^
    SF_THRESHOLD 100 CLUSTER_MAX 20 CLUSTER_TARGET 15 ^
    EMA_ALPHA 0.5 TEMPORAL_WINDOW 600
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| `SF_THRESHOLD` | **100** | **HIGH** | Lower = denser graph = more pooling. **100 is optimal** (93.8% SR). Higher values reduce quality |
| `CLUSTER_MAX` | **20** | **HIGH** | CM=30 times out at V=1000. CM=20 gives best quality/time tradeoff (91.6% SR, 4531s) |
| `CLUSTER_TARGET` | **15** | Low | Minimal impact (~2pp across 5-30 range). 15 is safe |
| `INTERVAL` | **120** | **HIGH** | Larger batches = better pooling. IV=120 optimal (90.9% SR). IV=60 was suboptimal |
| `EMA_ALPHA` | 0.3–0.7 | Low | Higher = more reactive to demand changes. 0.5 is neutral |
| `TEMPORAL_WINDOW` | **300–900** | Medium | Pre-filter range. Should be ≥ MAX_WAITING + MAX_DETOUR/2 |
| `RTV_TIMELIMIT` | 500–1000 | Low | Less critical since clusters are small |
| `VEHICLE_LIMIT` | 50–1000 | Low | Scales well due to decomposition |

> [!IMPORTANT]
> **Optimal parameters (from V=1000 Tier 2 sweep, April 2026):**
> - `SF_THRESHOLD 100`: Densest feasible graph → best pooling (93.8% SR)
> - `CLUSTER_MAX 20`: ILP tractable, good quality. CM=30 causes timeout
> - `INTERVAL 120`: Larger batches enable better pooling combinations

### 7.3 SEMI_CENTRALIZED_CTA

```powershell
.\build\prog.exe 4 PIPELINE_MODE SEMI_CENTRALIZED_CTA VEHICLE_LIMIT 200 ^
    INITIAL_TIME 70000 FINAL_TIME 73000 INTERVAL 60 ^
    MAX_WAITING 300 MAX_DETOUR 600 ^
    SF_THRESHOLD 300 CLUSTER_MAX 20 CLUSTER_TARGET 12
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| `CLUSTER_MAX` | **15–25** | **CRITICAL** | CTA is exponential in cluster size. Keep ≤25 |
| `CLUSTER_TARGET` | **10–15** | High | Smaller than SEMI_CENTRALIZED due to CTA cost |
| CTA time limit | 3.0s (hardcoded) | High | Limits DFS per origin. May miss trips if too low |

> [!CAUTION]
> CTA enumerates **all** feasible trips via DFS. For 28 requests it found 49,143 trips. For clusters >30 requests, this can be millions. **Always use `CLUSTER_MAX ≤ 25`** with CTA mode.

### 7.4 B2: GEO_GRID

```powershell
.\build\prog.exe 4 PIPELINE_MODE GEO_GRID VEHICLE_LIMIT 500 ^
    INITIAL_TIME 70000 FINAL_TIME 80000 INTERVAL 60 ^
    MAX_WAITING 300 MAX_DETOUR 600 RTV_TIMELIMIT 1000
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| Grid size | Fixed 4×4 | — | Grid dimensions are hardcoded for reproducibility |
| Others | Same as SEMI_CENTRALIZED | — | Grid ignores SF_THRESHOLD, EMA_ALPHA, TEMPORAL_WINDOW, CLUSTER_TARGET |

> [!NOTE]
> GEO_GRID uses a **fixed 4×4 grid** (16 cells) computed from the bounding box of request origins. It ignores `SF_THRESHOLD`, `EMA_ALPHA`, `TEMPORAL_WINDOW`, and `CLUSTER_TARGET`.

### 7.5 B3: GREEDY

```powershell
.\build\prog.exe 2 PIPELINE_MODE GREEDY VEHICLE_LIMIT 1000 ^
    INITIAL_TIME 70000 FINAL_TIME 100000 INTERVAL 60 ^
    MAX_WAITING 300 MAX_DETOUR 600
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| `VEHICLE_LIMIT` | 100–1000 | Low | Very fast regardless of fleet size |
| `MAX_WAITING` | **200–400** | **HIGH** | Directly controls match radius |

> [!NOTE]
> GREEDY ignores `RTV_TIMELIMIT`, `SF_THRESHOLD`, and all Phase 1 parameters. Only `MAX_WAITING` and `MAX_DETOUR` affect matching quality.

### 7.6 A1: ABLATION_NO_ADAPTIVE

Same parameters as SEMI_CENTRALIZED. The only difference is that `EPOCH_MIN` and `EPOCH_MAX` are forced to equal `INTERVAL`, disabling adaptive epoch sizing.

### 7.7 A2: ABLATION_NO_PHASE3

Same parameters as SEMI_CENTRALIZED. Phase 3 is simply skipped. Use this to measure the improvement from conflict resolution.

### 7.8 A3: ABLATION_KMEANS

```powershell
.\build\prog.exe 4 PIPELINE_MODE ABLATION_KMEANS VEHICLE_LIMIT 500 ^
    INITIAL_TIME 70000 FINAL_TIME 80000 INTERVAL 60 ^
    MAX_WAITING 300 MAX_DETOUR 600 RTV_TIMELIMIT 1000 ^
    CLUSTER_TARGET 15 CLUSTER_MAX 20
```

| Parameter | Recommended | Sensitivity | Notes |
|-----------|-------------|-------------|-------|
| `CLUSTER_TARGET` | 15 | Medium | K = N / target determines number of K-means clusters |
| `SF_THRESHOLD` | N/A | — | Not used — K-Means uses geographic coordinates only |

---

## 8. Build & Run Instructions

### 8.1 Prerequisites

- **MSYS2** with MinGW-w64 `ucrt64` toolchain
- **g++ 14.2+** (C++17 support required)
- **HiGHS 1.8.0** (`pacman -S mingw-w64-ucrt-x86_64-highs`)
- **CMake 3.15+** (`pacman -S mingw-w64-ucrt-x86_64-cmake`)

### 8.2 Build

```powershell
$env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"

cd c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator\build
cmake -G "MinGW Makefiles" -DCMAKE_C_COMPILER=gcc -DCMAKE_CXX_COMPILER=g++ -Wno-dev ..
mingw32-make -j4
```

### 8.3 Run

```powershell
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
cd c:\Users\bmlla\OneDrive\Desktop\mastre\implementation\OpenRidepoolSimulator

# Quick validation (10 vehicles, 5 minutes)
.\build\prog.exe 2 PIPELINE_MODE SEMI_CENTRALIZED VEHICLE_LIMIT 10 ^
    INITIAL_TIME 70000 FINAL_TIME 70500 INTERVAL 60 RTV_TIMELIMIT 500

# Full experiment (500 vehicles, 1 hour peak)
.\build\prog.exe 4 PIPELINE_MODE SEMI_CENTRALIZED VEHICLE_LIMIT 500 ^
    INITIAL_TIME 70000 FINAL_TIME 80000 INTERVAL 60 RTV_TIMELIMIT 1000 ^
    SF_THRESHOLD 300 CLUSTER_MAX 20 CLUSTER_TARGET 15

# Run all experiments
powershell -ExecutionPolicy Bypass -File run_experiments.ps1
```

### 8.4 Output Files

| File | Location | Content |
|------|----------|---------|
| `results.log` | `RESULTS_DIRECTORY/` | Aggregate metrics (service rate, avg wait, avg delay, shared rate) |
| `epoch_metrics.csv` | `RESULTS_DIRECTORY/` | Per-epoch metrics with columns: `time`, `mode`, `clusters`, `phase1_s`, `phase2_s`, `phase3_s`, `p2_assignments`, `gc_recovered`, `boundary_identified`, `total_assignments` |
| `rebalance.log` | `RESULTS_DIRECTORY/` | Per-epoch rebalancing decisions |
| `ilp.csv` | `RESULTS_DIRECTORY/` | Per-epoch ILP solver diagnostics: `Time`, `Obj`, `SolverTime`, `AbsGap`, `RelGap`, `NumAssigned`, `Status` |
| `stdout.log` | `RESULTS_DIRECTORY/` | Full console output (when using experiment runner) |

---

## 9. Experiment Design Guide

### 9.1 Recommended Experiment Matrix

| Experiment | Variable | Fixed | Modes | Purpose |
|-----------|----------|-------|-------|---------|
| **E1: Validation** | — | V=50, T=5min | All 8 | Smoke test: all modes run correctly, exercises pooling logic at ~35% supply/demand |
| **E2: Scalability** | V ∈ {50, 100, 200, 500, 1000} | T=30min peak | B1, Proposed | Computation time scaling |
| **E3: Full Comparison** | — | V=200, T=30min | All 8 | Service rate + time head-to-head |
| **E4: Ablation** | — | V=200, T=30min | Proposed, A1, A2, A3 | Contribution of each component |
| **E5: SF Sensitivity** | δ ∈ {100, 200, 300, 400, 500} | V=200, T=30min | Proposed | Optimal SF_THRESHOLD |
| **E6: Cluster Size** | C_max ∈ {15, 20, 25, 30, 40} | V=200, T=30min | Proposed | Optimal CLUSTER_MAX |

### 9.2 Key Metrics

| Metric | Formula | Scope | Interpretation |
|--------|---------|-------|-----------|
| **Service Rate** | `boarded / total_entered × 100%` | All requests that entered the system | Primary quality metric. Includes requests still pending at final epoch. |
| **Avg Waiting Time** | `mean(boarding_time - entry_time)` | **Served requests only** | Time from request submission to vehicle arrival. Unserved requests are excluded. |
| **Avg Delay** | `mean(alighting_time - boarding_time - ideal_traveltime)` | **Completed trips only** (alighted passengers) | Additional in-vehicle time beyond direct trip. Excludes requests still in transit. |
| **Shared Rate** | `shared_passengers / total_alighted × 100%` | **Completed trips only** | Fraction of passengers who shared their vehicle with at least one other passenger. Measured per passenger, not per trip. |
| **Mean Passengers** | `total_passenger_seconds / (elapsed_time × fleet_size)` | All vehicles | Average occupancy across the fleet. Values < 1 indicate mostly empty vehicles. |
| **Total VMT** | `Σ vehicle.get_distance_traveled()` | All vehicles | Total vehicle-seconds of travel. Network uses time-based weights; `vmt_vehicle_seconds` is the raw metric. |
| **Total VMT km_approx** | `Total VMT × 8.3 / 1000` | All vehicles | Approximate km using Manhattan avg speed 8.3 m/s (30 km/h). Label `km_approx` acknowledges conversion. For comparison with Alonso-Mora (2017). |
| **Occupied VMT** | `Total VMT - Rebalance VMT` | All vehicles | Vehicle-seconds spent carrying passengers or en-route to pickups. Excludes empty rebalancing travel. |
| **VMT per Served** | `Total VMT / served_count` | Per served request | Average vehicle travel time cost per served request. Lower indicates more efficient routing. |
| **Computation Time** | Wall-clock per epoch (stopwatch) | Per run | Scalability metric. Affected by thread count, solver settings, and cluster sizes. |

### 9.3 Statistical Approach

The simulator is **deterministic** for fixed inputs (fixed seed, fixed threads, fixed platform). All experiments use **single deterministic runs** and report results as point estimates, consistent with published work on deterministic simulators (Alonso-Mora 2017, Zalesak 2025).

If initial runs reveal variance > 1% across identical configurations (due to thread scheduling or `unordered_map` iteration order), the plan will be revised to include 3 repetitions per configuration with shuffled vehicle starting positions.

**For future extension** (if multi-run data is collected):
- Use different days from the TLC dataset (e.g., Monday/Wednesday/Friday)
- Or use different random initial vehicle positions (shuffle vehicle CSV rows)
- Do **not** simply shift `INITIAL_TIME` by ±100s — this produces near-identical demand windows
- Report mean ± std and Wilcoxon signed-rank test (p < 0.05) for pairwise comparisons

---

## 10. Additional Technical Notes

### 10.1 Parallelism Model

Phase 2 clusters are processed **sequentially** in the current implementation (for-loop over clusters in `main.cpp`). The internal RTV-graph construction within each cluster uses the C++ thread pool (`threads.hpp`) with a configurable number of worker threads (1st CLI argument).

**Per-cluster timing instrumentation:** Each cluster's ILP/CTA solve time is recorded individually and logged to `cluster_times.csv`. The epoch-level log (`epoch_metrics.csv`) includes both:
- `phase2_s` — actual sequential wall-clock time (sum of all cluster solve times + overhead)
- `phase2_parallel_s` — theoretical parallel time (`max(cluster_solve_times)`)

The **Theoretical Parallel Time** represents the wall-clock time Phase 2 would require if all clusters were processed concurrently on independent cores. This is computed as `max(cluster_times)` per epoch, since in a parallel deployment the epoch completes when the slowest cluster finishes.

This approach is standard in distributed systems literature and allows the thesis to report the architecture's true parallelization potential without requiring a full concurrent implementation. Representative measurements at V=200 will be reported in the thesis results chapter.

> **Note**: The theoretical parallel time is an upper bound assuming zero inter-cluster communication cost. A real parallel implementation would incur thread-launch overhead, memory synchronization, and load-balancing costs.

### 10.2 Vehicle State at Epoch Boundary

Mid-trip vehicles **cannot** receive new assignments until their current trip completes. The `pending_requests` field tracks in-progress trips. At each epoch, only vehicles with `passengers.empty() && pending_requests.empty()` are eligible for new assignments. There is no re-routing.

### 10.3 ILP Solver Notes

- **No warm start**: HiGHS is invoked fresh each epoch with no initial solution. For the small cluster-scale ILPs (≤20 variables), this is not a bottleneck.
- **HiGHS vs MOSEK equivalence**: Both solve the same MIP formulation. HiGHS is open-source and produces equivalent optimal solutions for problems of this scale. Solution quality was verified by comparing service rates on identical inputs.
- **`RMT_REWARD`** (100.0): Legacy constant from the original simulator. Only active when `ASSIGNMENT_OBJECTIVE=AO_RMT` (default is `AO_SERVICERATE`). Can be safely ignored.

### 10.4 Node Indexing

CSV files use **1-indexed** nodes. The conversion `stoi(node) - 1` is applied exactly twice: in `csvreader.cpp` at vehicle loading (line 77) and request loading (lines 127–128). All downstream code uses 0-indexed nodes exclusively.

## 11. Known Limitations

The following limitations apply to the current implementation. They should be acknowledged in the thesis and considered when interpreting experimental results.

| Limitation | Impact | Mitigation |
|------------|--------|------------|
| **No mid-trip rerouting** | Vehicles committed to a trip cannot accept better matches until completion | Reduces service rate vs real-world systems; consistent across all modes |
| **Sequential cluster processing** | Phase 2 clusters are processed in a for-loop, not in parallel | Per-cluster timing is logged; theoretical parallel time is computed as `max(cluster_times)` per epoch |
| **No ILP warm start** | HiGHS is invoked fresh each epoch with no initial solution | Acceptable for small cluster-scale ILPs (≤20 variables); would matter at larger scale |
| **CTA hard timeout** (3s) | DFS enumeration stops after 3 seconds, returning partial results | May miss optimal trips in large clusters; mitigated by CLUSTER_MAX=20 |
| **Cluster-aware rebalancing is heuristic** | Cross-cluster dispatch uses weighted demand score, not global LP | May not find optimal rebalancing; designed to preserve decomposition structure |
| **Single-day dataset** | All experiments use the same day of NYC TLC data | Limits generalizability; different days/cities may behave differently |
| **Louvain is non-deterministic** | Community detection may produce slightly different partitions across runs with different tie-breaking | Thread count and random seed should be fixed; variance should be reported |
| **No demand forecasting feedback loop** | EMA-smoothed arrival rates update cluster epochs but do not influence assignment quality | Phase 1 adapts to demand volume but not demand pattern changes |
| **SC SR below GEO_GRID at V≤500** | Louvain's geographically dispersed clusters increase pickup travel; GEO_GRID geographic compactness wins on raw SR by 2–3pp | SC compensates with 48s/passenger waiting time savings; **crossover confirmed at V=1000: SC=92.9% vs GEO=75.1% (+17.8pp)** | 
| **K-Means slightly outperforms Louvain at V=500 (+1.3pp SR)** | Geographic coordinate clustering provides compact clusters | At V=1000: Louvain wins (+1.4pp SR over K-Means). Crossover occurs at V≈800 |
| **Phase 3 has marginal impact (~0.3pp)** | Phase 3 recovers boundary requests but the improvement is small | Fleet-availability guard added (April 2026). Impact: SC=92.9% vs A2=92.5% (+0.4pp AM) |
| **B1 completely non-viable at V=1000** | B1 collapses to 13.9% AM / 4.4% PM at V=1000, all runs timeout (6h) | Documents B1's fundamental scalability limitation. SC is 6.7× higher SR at V=1000 |
| **SC MAX_WAITING sensitivity** | SC peaks at MW=300-420 then drops at MW=600 (ILP grows too large) | Optimal MW=300 confirmed. B1 collapses at MW>300 (SR→0%) |
| **10 SC sweeps timed out** | S3(all), S5(IV≤60), S4(MW≥420) with old defaults CM=30 | Resolved by correcting defaults: CM=20, IV=120 |

### 11.1 Determinism

The simulator is **nearly deterministic** for a fixed input configuration:
- Request and vehicle loading order is deterministic (CSV order)
- ILP solver (HiGHS) produces deterministic results for the same input
- Network travel times are pre-computed and deterministic

**Sources of potential non-determinism:**
- Louvain community detection uses `std::unordered_map` iteration order (platform-dependent)
- K-Means++ seeding uses a fixed seed (`rng(42)`) but results may vary across compilers
- Thread scheduling in RTV-graph construction can affect tie-breaking order

For thesis experiments, all runs should use:
- **Fixed thread count** (e.g., `THREADS=4`)
- **Fixed random seed** (hardcoded in K-Means)
- **Same compiler and platform** (MSYS2/MinGW g++ 14.2)

If non-determinism is observed, report mean ± std over 3–5 repetitions.

---

> [!TIP]
> **Quick start for thesis experiments**: Run E3 first (`V=200, T=30min, all modes`). This gives you the comparison table in under 30 minutes. Then run E2 for scalability curves and E5/E6 for parameter sensitivity analysis.
