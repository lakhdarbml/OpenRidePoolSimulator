/*
 * Carpooling Tree Algorithm (CTA) — Phase 2 enhanced trip enumeration.
 *
 * Implements the Wang & Du (2022) CTA algorithm extended for n ≥ 3
 * passengers within the decomposed cluster context. This replaces/supplements
 * the Alonso-Mora clique expansion with a more efficient depth-first search
 * approach on a compressed Graphic Solution Space.
 *
 * Pipeline:
 *   1. BuildGraphicSolutionSpace — 4-type connection graph over O/D nodes
 *   2. CTA — DFS with 3-condition pruning (capacity, time window, precedence)
 *   3. Assignment — ILP for small clusters, greedy for large ones
 *
 * Reference: Phase 2 Detailed Report — Wang & Du (2022) Algorithm 1
 */

#ifndef CTA_HPP
#define CTA_HPP

#include "cluster.hpp"
#include "network.hpp"
#include "request.hpp"
#include "trip.hpp"
#include "vehicle.hpp"

#include <map>
#include <vector>

// ─── CTA node type ─────────────────────────────────────────────────────
struct CTANode
{
    int request_idx;    // index into cluster's request vector
    bool is_pickup;     // true = origin, false = destination
    int network_node;   // actual node ID in the road network
    double earliest;    // earliest feasible arrival time
    double latest;      // latest feasible arrival time
};

// ─── CTA edge in the Graphic Solution Space ────────────────────────────
struct CTAEdge
{
    int from;           // index into CTANode vector
    int to;
    double travel_time; // τ(from, to) pre-computed
};

// ─── A feasible trip found by CTA ──────────────────────────────────────
struct CTATrip
{
    std::vector<int> route;       // ordered sequence of CTANode indices
    std::vector<Request*> requests; // participating requests
    double total_delay;           // sum of passenger delays
    double total_time;            // total route time
};

namespace cta
{

/*
 * BuildGraphicSolutionSpace: Construct G(N*, E*) from Wang & Du (2022).
 *
 * Creates a compressed directed graph with 2×|C_k| nodes (one origin + one
 * destination per request). Edges encode the 4 connection types:
 *   1. Origin → Origin  (o_i → o_j)
 *   2. Dest → Dest      (d_i → d_j)
 *   3. Origin → Dest    (o_i → d_j)
 *   4. Dest → Origin    (d_i → o_j)
 *
 * Plus self-edges o_i → d_i for solo trips.
 */
void build_solution_space(
    std::vector<Request*> const& requests,
    Network const& network,
    int max_waiting, int max_detour,
    std::vector<CTANode>& nodes,
    std::vector<std::vector<CTAEdge>>& adj);

/*
 * CTA: Carpooling Tree Algorithm — DFS with 3-condition pruning.
 *
 * Starting from each origin node, explores all feasible multi-passenger
 * routes via depth-first search on G(N*, E*), pruning branches that violate:
 *   C1: Capacity (on-board count > ν)
 *   C2: Time window (arrival outside [earliest, latest])
 *   C3: Precedence (destination visited before its origin)
 *
 * Returns all feasible trips found.
 */
std::vector<CTATrip> enumerate_trips(
    std::vector<Request*> const& requests,
    std::vector<CTANode> const& nodes,
    std::vector<std::vector<CTAEdge>> const& adj,
    int vehicle_capacity,
    double cta_time_limit = 3.0);

/*
 * Full CTA-based Phase 2 pipeline for a single cluster.
 *
 * Steps:
 *   1. Build Graphic Solution Space G(N*, E*)
 *   2. Run CTA to enumerate feasible trips
 *   3. Filter trips by vehicle feasibility
 *   4. Assign vehicles to trips (ILP or greedy)
 *
 * Returns vehicle-to-trip assignments.
 */
std::map<Vehicle*, Trip> cta_assignment(
    Cluster const& cluster,
    Network const& network,
    int time,
    int max_waiting, int max_detour, int vehicle_capacity, double time_limit = 600.0);

} // namespace cta

#endif /* CTA_HPP */
