// settings.hpp

#ifndef SETTINGS_HPP
#define SETTINGS_HPP

#define MISS_COST  10000000.0 // 100000
#define RMT_REWARD 100.0

#define OPTIMIZER_VERBOSE true
#define SIMULATOR_VERBOSE false
#define PRUNING_RV_K 0 // 30 // 0 // 30        // Heuristic that only connects requests with nearest k vehicles.
#define PRUNING_RR_K 0 //10    // Heuristic that only connects requests with nearest k requests.

enum Algorithm {ILP_FULL};
enum Ctsp {FULL, FIX_ONBOARD, FIX_PREFIX, MEGA_TSP};
enum CtspObjective {CTSP_VMT, CTSP_TOTALDROPOFFTIME, CTSP_TOTALWAITING};
enum AssignmentObjective {AO_SERVICERATE, AO_RMT};
enum PipelineMode {
    CENTRALIZED,          // B1: Original Alonso-Mora (global ILP)
    SEMI_CENTRALIZED,     // Proposed: Louvain + per-cluster ILP + Phase 3
    BASELINE_CTA,         // B4: Wang & Du (2022) CTA enumeration + Phase 3
    GEO_GRID,             // B2: Geographic grid decomposition + ILP
    GREEDY,               // B3: Greedy nearest-vehicle (no pooling)
    ABLATION_NO_ADAPTIVE, // A1: Semi-centralized but fixed epoch (no adaptive Δt)
    ABLATION_NO_PHASE3,   // A2: Semi-centralized but skip Phase 3
    ABLATION_KMEANS       // A3: K-means decomposition instead of Louvain
};

#include<string>
extern Algorithm ALGORITHM;
extern double alpha;
extern AssignmentObjective ASSIGNMENT_OBJECTIVE;
extern int CARSIZE;
extern Ctsp CTSP;
extern CtspObjective CTSP_OBJECTIVE;
extern std::string DATAROOT;
extern int DWELL_ALIGHT;
extern int DWELL_PICKUP;
extern std::string EDGECOST_FILE;
extern int FINAL_TIME;
extern int INITIAL_TIME;
extern int INTERVAL;
extern bool LAST_MINUTE_SERVICE;                // Feature does not work with dwell times.
extern int MAX_DETOUR;
extern int MAX_WAITING;
extern std::string REQUEST_DATA_FILE;
extern std::string RESULTS_DIRECTORY;
extern int RTV_TIMELIMIT;
extern std::string TIMEFILE;
extern std::string VEHICLE_DATA_FILE;
extern int VEHICLE_LIMIT;
extern PipelineMode PIPELINE_MODE;

// Phase 1 configuration parameters
extern double SF_THRESHOLD;
extern int CLUSTER_MAX;
extern int CLUSTER_TARGET;
extern double EPOCH_MIN;
extern double EPOCH_MAX;
extern double EMA_ALPHA;
extern double TEMPORAL_WINDOW;
extern bool USE_CLUSTER_REBALANCE;
extern int LOUVAIN_SEED;

void initialize(int argc, char** argv);

#endif
