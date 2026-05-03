# OpenRidepoolSimulator (Extended: Semi-Centralized Architecture)

This repository is a major fork and extension of the original **OpenRidepoolSimulator** introduced in ["Ride-pool Assignment Algorithms: Modern Implementation and Swapping Heuristics"](https://arxiv.org/abs/2504.10649) (Zalesak et al., 2025). 

The original C++ framework provided a robust simulation engine implementing the centralized RTV-graph method (Alonso-Mora et al., 2017) and basic greedy insertions. 

**Our Contributions:**
We have substantially extended the architecture to solve the city-scale Dynamic Ride-Sharing Problem (DRSP) by implementing a highly scalable **Semi-Centralized Architecture**. Our key additions include:

1. **Phase 1: Shareability-Based Decomposition**
   - Implemented dynamic spatial partitioning using shareability graphs and **Louvain community detection**.
   - Added **Adaptive Epoch Processing** driven by Exponential Moving Average (EMA) to adjust batching windows based on localized demand.
2. **Phase 2: Parallel Intra-Cluster Matching**
   - Multi-passenger matching using local RTV-graphs that execute in parallel across clusters.
3. **Phase 3: Conflict Resolution & Rebalancing**
   - Added a global Mini-MIP to recover boundary/cross-cluster requests.
   - Implemented a **Totally-Unimodular (TU) LP solver** for predictive idle fleet rebalancing.
4. **HPC Validation Suite**
   - Ported to Linux (CMake/GCC) with a bash-based experiment runner utilizing GNU `parallel` for high-performance multi-core execution.

## Original Framework Features

The base design allows flexibility to control:
* Batching intervals
* Map, vehicle, and request inputs
* Easily create your own assignment algorithms
* Easily create your own rebalancing policy
* Insert your own CTSP subproblem heuristic
* Easily change parameters for RTV graph generation

## Compilation and Execution

The software is tested on Linux with the G++ compiler. Optimization is written with Mosek Optimizer version 8.1.0.56. We also include a CMake build system for easier compilation on modern Linux distributions.

To compile the program using the original makefile, enter the directory and run:
```bash
make
```

To run the simulator:
```bash
./prog x [KEYWORDS]
```
where `x` is the number of threads the simulator may use in parallel. 

Example running with 500 vehicles:
```bash
./prog 8 VEHICLE_LIMIT 500
```

### Key Parameters (see `settings.cpp` for more):
* `DATAROOT` - (default "./data") location to look for simulation inputs
* `RESULTS_DIRECTORY` - (default "results") location to write results to
* `VEHICLE_LIMIT` - (default no limit) maximum number of vehicles
* `MAX_WAITING` - (default 300) maximum waiting time
* `MAX_DETOUR` - (default 600) maximum detour
* `REQUEST_DATA_FILE` - (default requests.csv) Input request file
* `CARSIZE` - (default 4) maximum vehicle capacity
* `INTERVAL` - (default 60) time between assignment epochs

## Credits and Acknowledgments
* **Original Framework:** Produced by Matthew Zalesak and Vindula Jayawardana. [GitHub Repository](https://github.com/MAS-Research/OpenRidepoolSimulator)
* **Semi-Centralized Extension:** Lakhdar BML. [Extended Repository](https://github.com/lakhdarbml/OpenRidePoolSimulator)
