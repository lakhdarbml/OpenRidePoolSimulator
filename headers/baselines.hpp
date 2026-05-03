/*
 * Baseline and Ablation Decomposition Strategies.
 *
 * Implements alternative decomposition methods for comparison:
 *   B2: Geographic Grid — uniform lat/lon grid partitioning
 *   A3: K-Means — coordinate-based K-means clustering
 *
 * These produce Cluster objects with the same interface as Phase 1 Louvain,
 * allowing drop-in replacement in the pipeline.
 */

#ifndef BASELINES_HPP
#define BASELINES_HPP

#include "cluster.hpp"
#include "network.hpp"
#include "request.hpp"
#include "shareability.hpp"  // For Phase1Config, assign_vehicles, compute_adaptive_epochs
#include "vehicle.hpp"

#include <vector>

namespace baselines
{

/*
 * B2: Geographic Grid Decomposition.
 *
 * Divides the service area into a regular grid of cells based on
 * latitude/longitude. Each cell becomes a cluster. The grid dimensions
 * are chosen to target approximately cluster_target requests per cell.
 *
 * This is the simplest decomposition baseline — no shareability consideration.
 */
std::vector<Cluster> geographic_grid(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config);

/*
 * A3: K-Means Clustering on Request Origins.
 *
 * Clusters requests based on geographic proximity of their origins
 * using Lloyd's K-means algorithm. The number of clusters K is
 * determined as ceil(|R| / cluster_target).
 *
 * This tests whether geographic proximity alone (without shareability
 * weighting) produces competitive decompositions.
 */
std::vector<Cluster> kmeans_clustering(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config);

/*
 * B3: Greedy Nearest-Vehicle Insertion.
 *
 * A simple greedy baseline that assigns each request to the nearest
 * idle vehicle. No pooling, no ILP — pure nearest-neighbor matching.
 *
 * Returns assignment map directly (bypasses Phase 2 entirely).
 */
std::map<Vehicle*, Trip> greedy_insertion(
    std::vector<Vehicle*> const& vehicles,
    std::vector<Request*> const& requests,
    Network const& network,
    int time);

} // namespace baselines

#endif /* BASELINES_HPP */
