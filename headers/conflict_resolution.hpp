/*
 * Conflict Resolution & Fleet Rebalancing — Phase 3 of the semi-centralized architecture.
 *
 * Implements:
 *   1. Boundary request identification (cross-cluster, unmatched, expiry risk)
 *   2. Global Controller (GC) mini-ILP for boundary resolution
 *   3. Demand forecast update (EMA λ_k feedback to Phase 1)
 *
 * Reference: Phase 3 Detailed Report — Chapter 3.3 of the thesis.
 */

#ifndef CONFLICT_RESOLUTION_HPP
#define CONFLICT_RESOLUTION_HPP

#include "cluster.hpp"
#include "network.hpp"
#include "request.hpp"
#include "trip.hpp"
#include "vehicle.hpp"

#include <map>
#include <vector>

namespace conflict_resolution
{

/*
 * IdentifyBoundaryRequests: Find requests at cluster boundaries.
 *
 * A request r is a boundary request if any of:
 *   1. r was unmatched by its cluster's Phase 2
 *   2. r's origin and destination span different clusters
 *   3. r is at risk of expiring (entry_time + MAX_WAITING close)
 *
 * Returns: vector of boundary requests to be re-processed by GC.
 */
std::vector<Request*> identify_boundary_requests(
    std::vector<Cluster> const& clusters,
    std::map<Vehicle*, Trip> const& cluster_assignments,
    int time, int max_waiting);

/*
 * GC_Resolve: Solve a mini-ILP for boundary request assignment.
 *
 * This uses a reduced-scale ILP that only considers:
 *   - Boundary requests (R_bnd)
 *   - Idle vehicles across all clusters
 *   - Trip sizes limited to ≤ 2 passengers (for speed)
 *
 * Returns: additional vehicle-trip assignments.
 */
std::map<Vehicle*, Trip> gc_resolve(
    std::vector<Request*> const& boundary_requests,
    std::vector<Vehicle*> const& idle_vehicles,
    Network const& network,
    int time);

/*
 * MergeAssignments: Combine per-cluster assignments with GC resolution.
 *
 * Priority: GC assignments override cluster assignments for the same vehicle.
 */
std::map<Vehicle*, Trip> merge_assignments(
    std::map<Vehicle*, Trip> const& cluster_assignments,
    std::map<Vehicle*, Trip> const& gc_assignments);

/*
 * UpdateDemandForecast: Update λ_k using EMA for each cluster.
 * Called after assignment completion to feed back to Phase 1.
 */
void update_demand_forecast(
    std::vector<Cluster>& clusters,
    double ema_alpha);

} // namespace conflict_resolution

#endif /* CONFLICT_RESOLUTION_HPP */
