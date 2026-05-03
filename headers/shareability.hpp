/*
 * Shareability Decomposition Engine — Phase 1 of the semi-centralized architecture.
 *
 * Implements:
 *   1. Temporal pre-filtering of request pairs
 *   2. Shareability Function (SF) computation (3-state formula)
 *   3. Weighted shareability graph construction (edge weight = δ − SF)
 *   4. Louvain community detection for graph partitioning
 *   5. Cluster size enforcement via geographic bisection
 *   6. Vehicle-to-cluster assignment (nearest centroid)
 *   7. Adaptive epoch computation (Δt_k = clip(C_target / λ_k, Δt_min, Δt_max))
 *
 * Reference: Phase 1 Detailed Report — Chapter 3.1 of the thesis.
 */

#ifndef SHAREABILITY_HPP
#define SHAREABILITY_HPP

#include "cluster.hpp"
#include "network.hpp"
#include "request.hpp"
#include "vehicle.hpp"

#include <vector>
#include <map>

// ─── Phase 1 configuration parameters ──────────────────────────────────────
struct Phase1Config
{
    double sf_threshold    = 300.0;   // δ: SF threshold in seconds
    int    cluster_max     = 30;      // C_max: maximum requests per cluster
    int    cluster_target  = 15;      // C_target: target requests per cluster
    double epoch_min       = 10.0;    // Δt_min in seconds
    double epoch_max       = 120.0;   // Δt_max in seconds
    double ema_alpha       = 0.5;     // λ_k smoothing factor
    double temporal_window = 600.0;   // Δt_window: max |entry_time difference|
};

// ─── Shareability edge ─────────────────────────────────────────────────────
struct ShareabilityEdge
{
    int r1_idx;       // index into requests vector
    int r2_idx;
    double sf_value;  // computed SF(r1, r2)
    double weight;    // δ − SF (edge weight for Louvain)
};

namespace shareability
{

/*
 * ComputeSF: Compute the Shareability Function for a pair of requests.
 *
 * The SF considers 3 routing states:
 *   State 1: pickup r1 → pickup r2 → dropoff r1 → dropoff r2
 *   State 2: pickup r1 → pickup r2 → dropoff r2 → dropoff r1
 *   State 3: pickup r2 → pickup r1 → dropoff r1 → dropoff r2
 *   State 4: pickup r2 → pickup r1 → dropoff r2 → dropoff r1
 *
 * SF(r1,r2) = min over feasible states of the max per-passenger detour.
 *
 * Returns: SF value in seconds, or +inf if no feasible state exists.
 */
double compute_sf(Request const& r1, Request const& r2,
                  Network const& network, int max_detour);

/*
 * BuildShareabilityGraph: Construct the weighted shareability graph.
 *
 * For each pair (r_i, r_j) with |entry_time_i - entry_time_j| ≤ Δt_window:
 *   - Compute SF(r_i, r_j)
 *   - If SF < δ: add edge with weight = δ − SF
 *
 * Returns a list of weighted edges.
 */
std::vector<ShareabilityEdge> build_graph(
    std::vector<Request*> const& requests,
    Network const& network,
    Phase1Config const& config,
    int max_detour);

/*
 * LouvainPartition: Weighted Louvain community detection.
 *
 * Partitions the request graph into communities that maximize
 * weighted modularity Q = (1/2m) Σ [A_ij - k_i k_j / 2m] δ(c_i, c_j).
 *
 * Returns: vector of community labels (one per request, same indexing).
 */
std::vector<int> louvain_partition(
    int num_nodes,
    std::vector<ShareabilityEdge> const& edges);

/*
 * EnforceSizeConstraints: Split oversized clusters via geographic bisection.
 *
 * Any cluster with |C_k| > C_max is split along the geographic median
 * (latitude or longitude, whichever has greater spread) until all
 * clusters satisfy the size constraint.
 */
void enforce_size_constraints(
    std::vector<Cluster>& clusters,
    int cluster_max);

/*
 * AssignVehicles: Assign vehicles to their nearest cluster centroid.
 *
 * Each idle vehicle is assigned to the cluster whose geographic centroid
 * (average origin coordinates) is closest. Busy vehicles are assigned
 * to the cluster containing their current pending request.
 */
void assign_vehicles(
    std::vector<Cluster>& clusters,
    std::vector<Vehicle*> const& vehicles,
    Network const& network);

/*
 * ComputeAdaptiveEpochs: Calculate per-cluster epoch lengths.
 *
 * Δt_k = clip(C_target / λ_k, Δt_min, Δt_max)
 *
 * where λ_k is the EMA-smoothed arrival rate for cluster k.
 */
void compute_adaptive_epochs(
    std::vector<Cluster>& clusters,
    Phase1Config const& config);

/*
 * Full Phase 1 pipeline: decompose requests into clusters.
 *
 * Steps:
 *   1. Build shareability graph with temporal pre-filtering
 *   2. Run Louvain community detection
 *   3. Enforce cluster size constraints
 *   4. Assign vehicles to clusters
 *   5. Compute adaptive epochs
 *
 * Returns: vector of Cluster objects ready for Phase 2.
 */
std::vector<Cluster> decompose(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config,
    int max_detour);

} // namespace shareability

#endif /* SHAREABILITY_HPP */
