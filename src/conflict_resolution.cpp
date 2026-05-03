/*
 * Conflict Resolution & Fleet Rebalancing — Phase 3 Implementation.
 *
 * The Global Controller (GC) identifies boundary requests that fell
 * through the cracks of cluster-level matching and attempts to recover
 * them via a simplified ILP over idle vehicles.
 *
 * Reference: Phase 3 Detailed Report (Chapter 3.3)
 */

#include "conflict_resolution.hpp"
#include "algorithms/ilp_common.hpp"
#include "routeplanner.hpp"
#include "settings.hpp"

#include <algorithm>
#include <iostream>
#include <set>

using namespace std;

namespace conflict_resolution
{

// ═══════════════════════════════════════════════════════════════════════════
// 1. BOUNDARY REQUEST IDENTIFICATION
// ═══════════════════════════════════════════════════════════════════════════

std::vector<Request*> identify_boundary_requests(
    std::vector<Cluster> const& clusters,
    std::map<Vehicle*, Trip> const& cluster_assignments,
    int time, int max_waiting)
{
    // ── Build membership maps ──────────────────────────────────────
    // Map each request to its home cluster ID
    map<Request*, int> request_home_cluster;
    for (auto const& c : clusters)
        for (auto* r : c.requests)
            request_home_cluster[r] = c.id;

    // Map each vehicle to its home cluster ID
    map<Vehicle*, int> vehicle_home_cluster;
    for (auto const& c : clusters)
        for (auto* v : c.vehicles)
            vehicle_home_cluster[v] = c.id;

    // Collect all assigned requests and their serving vehicle's cluster
    map<Request*, int> request_served_by_cluster;  // request → cluster of serving vehicle
    set<Request*> assigned_set;
    for (auto& [veh, trip] : cluster_assignments)
    {
        int veh_cluster = vehicle_home_cluster.count(veh) ? vehicle_home_cluster[veh] : -1;
        for (auto* r : trip.requests)
        {
            assigned_set.insert(r);
            request_served_by_cluster[r] = veh_cluster;
        }
    }

    // ── Identify boundary requests (OR logic) ──────────────────────
    set<Request*> boundary_set;  // use set for deduplication

    for (auto const& c : clusters)
    {
        for (auto* r : c.requests)
        {
            // Condition 1: Unmatched by Phase 2
            if (!assigned_set.count(r) && !r->assigned)
            {
                boundary_set.insert(r);
                continue;
            }

            // Condition 2: Cross-cluster assignment
            // Request is served by a vehicle from a DIFFERENT cluster
            if (request_served_by_cluster.count(r))
            {
                int home = request_home_cluster.count(r) ? request_home_cluster[r] : -1;
                int served_by = request_served_by_cluster[r];
                if (home >= 0 && served_by >= 0 && home != served_by)
                {
                    boundary_set.insert(r);
                    continue;
                }
            }

            // Condition 3: Expiry risk — close to MAX_WAITING deadline
            if (!r->assigned)
            {
                int time_remaining = r->latest_boarding - time;
                if (time_remaining < max_waiting / 3)  // Less than 1/3 of window left
                {
                    boundary_set.insert(r);
                }
            }
        }
    }

    vector<Request*> boundary_requests(boundary_set.begin(), boundary_set.end());

    cout << "[Phase3] Identified " << boundary_requests.size()
         << " boundary requests" << endl;

    return boundary_requests;
}


// ═══════════════════════════════════════════════════════════════════════════
// 2. GC MINI-ILP RESOLUTION
// ═══════════════════════════════════════════════════════════════════════════

std::map<Vehicle*, Trip> gc_resolve(
    std::vector<Request*> const& boundary_requests,
    std::vector<Vehicle*> const& idle_vehicles,
    Network const& network,
    int time)
{
    if (boundary_requests.empty() || idle_vehicles.empty())
        return {};

    // ── Fleet-availability guard ───────────────────────────────────────────
    // Reserve 15% of idle fleet for Phase 2 of the next epoch.
    // During peak demand (PM), consuming all idle vehicles in Phase 3
    // starves Phase 2 in the next epoch, reducing overall SR.
    // Only skip if the fleet is extremely stressed (very few idle vehicles).
    const size_t min_reserve = std::max((size_t)1,
                                         (size_t)(idle_vehicles.size() * 0.15));
    if (idle_vehicles.size() <= min_reserve)
    {
        cout << "[Phase3] Skipped — fleet too stressed ("
             << idle_vehicles.size() << " idle, need >"
             << min_reserve << " to activate)" << endl;
        return {};
    }

    // Use only the vehicles above the reserve threshold for Phase 3
    std::vector<Vehicle*> p3_vehicles(
        idle_vehicles.begin(),
        idle_vehicles.begin() + (idle_vehicles.size() - min_reserve));

    cout << "[Phase3] GC resolving " << boundary_requests.size()
         << " boundary requests with " << p3_vehicles.size()
         << " idle vehicles (reserve=" << min_reserve << " kept for P2)" << endl;

    // Build mini trip list: only single-request trips for speed
    // (GC resolution prioritizes coverage over pooling depth)
    map<Vehicle*, vector<Trip>> trip_list;

    for (auto* v : p3_vehicles)
    {
        vector<Trip> trips;

        // Empty trip (no assignment)
        Trip empty {};
        empty.cost = 0;
        trips.push_back(empty);

        for (auto* r : boundary_requests)
        {
            // Check feasibility: can this vehicle reach r in time?
            vector<Request*> req_list = {r};
            auto result = routeplanner::travel(*v, req_list, STANDARD, network, time);

            if (result.first >= 0)
            {
                Trip trip {};
                trip.cost = result.first;
                trip.order_record = result.second;
                trip.requests = {r};
                trips.push_back(trip);
            }
        }

        if (trips.size() > 1)  // Only include vehicles with feasible trips
            trip_list[v] = trips;
    }

    if (trip_list.empty())
    {
        cout << "[Phase3] No feasible GC assignments found" << endl;
        return {};
    }

    // Solve using existing ILP solver
    auto gc_assignments = ilp_common::ilp_assignment(trip_list, boundary_requests, time);

    // Filter out empty trips
    map<Vehicle*, Trip> result;
    for (auto& [v, trip] : gc_assignments)
    {
        if (!trip.requests.empty())
            result[v] = trip;
    }

    cout << "[Phase3] GC recovered " << result.size() << " assignments" << endl;
    return result;
}


// ═══════════════════════════════════════════════════════════════════════════
// 3. MERGE ASSIGNMENTS
// ═══════════════════════════════════════════════════════════════════════════

std::map<Vehicle*, Trip> merge_assignments(
    std::map<Vehicle*, Trip> const& cluster_assignments,
    std::map<Vehicle*, Trip> const& gc_assignments)
{
    // Start with cluster assignments
    map<Vehicle*, Trip> merged = cluster_assignments;

    // GC assignments take priority for vehicles not already assigned
    for (auto& [v, trip] : gc_assignments)
    {
        if (!merged.count(v))
            merged[v] = trip;
    }

    return merged;
}


// ═══════════════════════════════════════════════════════════════════════════
// 4. DEMAND FORECAST UPDATE
// ═══════════════════════════════════════════════════════════════════════════

void update_demand_forecast(
    std::vector<Cluster>& clusters,
    double ema_alpha)
{
    for (auto& c : clusters)
    {
        double observed_rate = (double)c.requests.size();
        c.prev_arrival_rate = c.arrival_rate;
        c.arrival_rate = ema_alpha * observed_rate
                       + (1.0 - ema_alpha) * c.prev_arrival_rate;
    }
}

} // namespace conflict_resolution
