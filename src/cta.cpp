/*
 * Carpooling Tree Algorithm (CTA) — Implementation.
 *
 * Wang & Du (2022) Algorithm 1, extended for n ≥ 3.
 * Operates on a compressed Graphic Solution Space G(N*, E*) instead
 * of the full road network, making it orders of magnitude faster
 * than clique expansion for small clusters.
 *
 * Reference: Phase 2 Detailed Report (Chapter 3.2)
 */

#include "cta.hpp"
#include "algorithms/ilp_common.hpp"
#include "routeplanner.hpp"
#include "settings.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <set>

using namespace std;

namespace cta
{

// ═══════════════════════════════════════════════════════════════════════════
// 1. BUILD GRAPHIC SOLUTION SPACE G(N*, E*)
// ═══════════════════════════════════════════════════════════════════════════

void build_solution_space(
    std::vector<Request*> const& requests,
    Network const& network,
    int max_waiting, int max_detour,
    std::vector<CTANode>& nodes,
    std::vector<std::vector<CTAEdge>>& adj)
{
    int N = requests.size();
    if (N == 0) return;

    // Create 2N nodes: index 2*i = origin_i, index 2*i+1 = destination_i
    nodes.resize(2 * N);
    for (int i = 0; i < N; i++)
    {
        Request* r = requests[i];
        int direct_time = network.get_time(r->origin, r->destination);

        // Origin node
        nodes[2*i].request_idx = i;
        nodes[2*i].is_pickup = true;
        nodes[2*i].network_node = r->origin;
        nodes[2*i].earliest = r->entry_time;
        nodes[2*i].latest = r->latest_boarding;

        // Destination node
        nodes[2*i+1].request_idx = i;
        nodes[2*i+1].is_pickup = false;
        nodes[2*i+1].network_node = r->destination;
        nodes[2*i+1].earliest = r->entry_time + direct_time;  // earliest possible arrival
        nodes[2*i+1].latest = r->latest_alighting;             // latest alighting
    }

    // Build adjacency list
    adj.resize(2 * N);

    for (int i = 0; i < N; i++)
    {
        Request* ri = requests[i];
        int o_i = ri->origin;
        int d_i = ri->destination;

        // Self-edge: o_i → d_i (solo trip always feasible)
        double t_solo = network.get_time(o_i, d_i);
        adj[2*i].push_back({2*i, 2*i+1, t_solo});

        for (int j = 0; j < N; j++)
        {
            if (i == j) continue;

            Request* rj = requests[j];
            int o_j = rj->origin;
            int d_j = rj->destination;

            // ── Type 1: Origin → Origin  (o_i → o_j) ──────────────
            // Vehicle picks up i then picks up j
            // Feasibility: arrival at o_j is within j's pickup window
            //              + can still reach d_i within i's drop window
            {
                double t_oi_oj = network.get_time(o_i, o_j);
                double t_oj_di = network.get_time(o_j, d_i);
                double arr_oj = ri->entry_time + t_oi_oj;

                if (arr_oj <= rj->latest_boarding &&
                    arr_oj + t_oj_di <= ri->latest_alighting)
                {
                    adj[2*i].push_back({2*i, 2*j, t_oi_oj});
                }
            }

            // ── Type 2: Dest → Dest  (d_i → d_j) ──────────────────
            // Vehicle drops off i then drops off j
            {
                double t_di_dj = network.get_time(d_i, d_j);
                // Check: some route reaching d_i can also reach d_j within j's window
                // Conservative: check that direct d_i→d_j stays within j's latest alighting
                double t_oi_di = network.get_time(o_i, d_i);
                double earliest_di = ri->entry_time + t_oi_di;
                if (earliest_di + t_di_dj <= rj->latest_alighting)
                {
                    adj[2*i+1].push_back({2*i+1, 2*j+1, t_di_dj});
                }
            }

            // ── Type 3: Origin → Dest  (o_i → d_j) ────────────────
            // After picking up i, go to j's destination (j already on board)
            {
                double t_oi_dj = network.get_time(o_i, d_j);
                double arr_dj = ri->entry_time + t_oi_dj;
                if (arr_dj <= rj->latest_alighting)
                {
                    adj[2*i].push_back({2*i, 2*j+1, t_oi_dj});
                }
            }

            // ── Type 4: Dest → Origin  (d_i → o_j) ────────────────
            // After dropping off i, go pick up j (sequential service)
            {
                double t_di_oj = network.get_time(d_i, o_j);
                double t_oi_di = network.get_time(o_i, d_i);
                double earliest_di = ri->entry_time + t_oi_di;
                if (earliest_di + t_di_oj <= rj->latest_boarding)
                {
                    adj[2*i+1].push_back({2*i+1, 2*j, t_di_oj});
                }
            }
        }
    }
}


// ═══════════════════════════════════════════════════════════════════════════
// 2. CTA — DEPTH-FIRST SEARCH WITH 3-CONDITION PRUNING
// ═══════════════════════════════════════════════════════════════════════════

// DFS state for CTA
struct CTAState
{
    vector<int> route;          // ordered CTA node indices
    set<int> visited;           // visited CTA nodes
    set<int> picked_up;         // request indices that have been picked up
    set<int> dropped_off;       // request indices that have been dropped off
    double cumulative_time;     // cumulative travel time from first pickup
    int occupancy;              // current on-board count
};

// Check if a route is complete (all picked up requests have been dropped off)
static bool is_complete(CTAState const& state, int num_requests)
{
    // Complete means: at least 1 request served, and all picked-up requests are dropped off
    if (state.picked_up.empty()) return false;
    return state.picked_up.size() == state.dropped_off.size();
}

std::vector<CTATrip> enumerate_trips(
    std::vector<Request*> const& requests,
    std::vector<CTANode> const& nodes,
    std::vector<std::vector<CTAEdge>> const& adj,
    int vehicle_capacity,
    double cta_time_limit)
{
    vector<CTATrip> all_trips;
    int N = requests.size();

    if (N == 0) return all_trips;

    auto start_time = chrono::high_resolution_clock::now();

    // Start CTA from each origin node
    for (int root_req = 0; root_req < N; root_req++)
    {
        int root = 2 * root_req;  // origin node of request root_req

        // Check time limit
        auto now = chrono::high_resolution_clock::now();
        double elapsed = 0.000001 * chrono::duration_cast<chrono::microseconds>(
            now - start_time).count();
        if (elapsed > cta_time_limit) break;

        // Initialize DFS stack
        // Stack stores (node_index, neighbor_index_to_explore_next, state_snapshot)
        CTAState initial;
        initial.route.push_back(root);
        initial.visited.insert(root);
        initial.picked_up.insert(root_req);
        initial.cumulative_time = nodes[root].earliest;  // start at entry_time
        initial.occupancy = 1;  // picked up first passenger

        // Iterative DFS using explicit stack
        struct StackFrame {
            CTAState state;
            int edge_idx;  // which edge to explore next from current node
        };

        vector<StackFrame> stack;
        stack.push_back({initial, 0});

        while (!stack.empty())
        {
            // Check time limit periodically
            if (all_trips.size() % 100 == 0)
            {
                now = chrono::high_resolution_clock::now();
                elapsed = 0.000001 * chrono::duration_cast<chrono::microseconds>(
                    now - start_time).count();
                if (elapsed > cta_time_limit) break;
            }

            StackFrame& frame = stack.back();
            int current = frame.state.route.back();

            // Check if current route is a complete trip
            if (is_complete(frame.state, N) && frame.state.route.size() > 1)
            {
                // Record this trip
                CTATrip trip;
                trip.route = frame.state.route;

                // Compute delay for each served request
                double total_delay = 0;
                for (int req_idx : frame.state.dropped_off)
                {
                    Request* r = requests[req_idx];
                    trip.requests.push_back(r);
                }
                trip.total_delay = total_delay;
                trip.total_time = frame.state.cumulative_time - nodes[frame.state.route[0]].earliest;
                all_trips.push_back(trip);

                // Don't stop — continue to find longer trips from this state
            }

            // Try next unexplored edge from current node
            bool moved_forward = false;
            auto const& edges = adj[current];

            while (frame.edge_idx < (int)edges.size())
            {
                CTAEdge const& edge = edges[frame.edge_idx];
                frame.edge_idx++;

                int next = edge.to;

                // Skip already visited nodes
                if (frame.state.visited.count(next))
                    continue;

                CTANode const& next_node = nodes[next];
                double t_arrival = frame.state.cumulative_time + edge.travel_time;

                // ── C1: Capacity constraint ───────────────────────
                int new_occupancy = frame.state.occupancy;
                if (next_node.is_pickup)
                    new_occupancy++;
                else
                    new_occupancy--;

                if (new_occupancy > vehicle_capacity)
                    continue;

                // ── C2: Time window constraint ────────────────────
                // Wait if arriving early
                if (t_arrival < next_node.earliest)
                    t_arrival = next_node.earliest;

                if (t_arrival > next_node.latest)
                    continue;

                // ── C3: Precedence constraint ─────────────────────
                // Can't drop off a request before picking it up
                if (!next_node.is_pickup)
                {
                    if (!frame.state.picked_up.count(next_node.request_idx))
                        continue;
                }

                // All checks passed — move forward
                CTAState new_state = frame.state;
                new_state.route.push_back(next);
                new_state.visited.insert(next);
                new_state.cumulative_time = t_arrival;
                new_state.occupancy = new_occupancy;

                if (next_node.is_pickup)
                    new_state.picked_up.insert(next_node.request_idx);
                else
                    new_state.dropped_off.insert(next_node.request_idx);

                stack.push_back({new_state, 0});
                moved_forward = true;
                break;
            }

            if (!moved_forward)
            {
                // Backtrack: all edges from current node explored
                stack.pop_back();
            }
        }
    }

    return all_trips;
}


// ═══════════════════════════════════════════════════════════════════════════
// 3. FULL CTA-BASED PHASE 2 PIPELINE
// ═══════════════════════════════════════════════════════════════════════════

std::map<Vehicle*, Trip> cta_assignment(
    Cluster const& cluster,
    Network const& network,
    int time,
    int max_waiting, int max_detour, int vehicle_capacity, double time_limit)
{
    cout << "[CTA] Starting CTA assignment for cluster " << cluster.id
         << " (" << cluster.requests.size() << " reqs, "
         << cluster.vehicles.size() << " vehs)" << endl;

    if (cluster.requests.empty() || cluster.vehicles.empty())
        return {};

    // Step 1: Build Graphic Solution Space
    vector<CTANode> nodes;
    vector<vector<CTAEdge>> adj;
    build_solution_space(cluster.requests, network, max_waiting, max_detour, nodes, adj);

    cout << "[CTA] G(N*,E*): " << nodes.size() << " nodes, ";
    int total_edges = 0;
    for (auto const& a : adj) total_edges += a.size();
    cout << total_edges << " edges" << endl;

    // Step 2: Run CTA to enumerate feasible trips
    auto cta_trips = enumerate_trips(cluster.requests, nodes, adj, vehicle_capacity, time_limit);
    cout << "[CTA] Enumerated " << cta_trips.size() << " feasible trips" << endl;

    if (cta_trips.empty())
        return {};

    // Step 3: Convert CTA trips to the existing Trip format and assign via ILP
    // Build trip list per vehicle (check which vehicles can execute each trip)
    map<Vehicle*, vector<Trip>> trip_list;

    for (auto* v : cluster.vehicles)
    {
        vector<Trip> vehicle_trips;

        // Empty trip option
        Trip empty {};
        empty.cost = 0;
        vehicle_trips.push_back(empty);

        for (auto const& ct : cta_trips)
        {
            // Check if vehicle can reach the first pickup in time
            int first_node = nodes[ct.route[0]].network_node;
            double approach_time = network.get_vehicle_time(*v, first_node);
            double arrival = time + approach_time;

            if (arrival > nodes[ct.route[0]].latest)
                continue;  // Can't reach pickup in time

            // Build route for the trip planner
            vector<Request*> req_list = ct.requests;
            auto result = routeplanner::travel(*v, req_list, STANDARD, network, time);

            if (result.first >= 0)
            {
                Trip trip {};
                trip.cost = result.first;
                trip.order_record = result.second;
                trip.requests = ct.requests;
                vehicle_trips.push_back(trip);
            }
        }

        if (vehicle_trips.size() > 1)
            trip_list[v] = vehicle_trips;
    }

    if (trip_list.empty())
    {
        cout << "[CTA] No executable trips found" << endl;
        return {};
    }

    // Step 4: Assign using ILP (small cluster) or greedy (large cluster)
    if ((int)cluster.requests.size() <= 15)
    {
        // ILP assignment
        auto assignments = ilp_common::ilp_assignment(trip_list, cluster.requests, time);

        // Filter empty trips
        map<Vehicle*, Trip> result;
        for (auto& [v, trip] : assignments)
            if (!trip.requests.empty())
                result[v] = trip;

        cout << "[CTA] ILP assigned " << result.size() << " trips" << endl;
        return result;
    }
    else
    {
        // Greedy assignment (Wang & Du 2022)
        // Sort trips: largest first, then by increasing cost
        struct RankedTrip {
            Vehicle* vehicle;
            Trip trip;
            int size;
            double cost;
        };

        vector<RankedTrip> ranked;
        for (auto& [v, trips] : trip_list)
            for (size_t i = 1; i < trips.size(); i++)  // skip empty trip at index 0
                ranked.push_back({v, trips[i], (int)trips[i].requests.size(), (double)trips[i].cost});

        sort(ranked.begin(), ranked.end(), [](RankedTrip const& a, RankedTrip const& b) {
            if (a.size != b.size) return a.size > b.size;  // larger trips first
            return a.cost < b.cost;                         // cheaper trips first
        });

        map<Vehicle*, Trip> result;
        set<Vehicle*> assigned_vehicles;
        set<Request*> assigned_requests;

        for (auto const& rt : ranked)
        {
            if (assigned_vehicles.count(rt.vehicle))
                continue;

            bool conflict = false;
            for (auto* r : rt.trip.requests)
                if (assigned_requests.count(r)) { conflict = true; break; }
            if (conflict) continue;

            result[rt.vehicle] = rt.trip;
            assigned_vehicles.insert(rt.vehicle);
            for (auto* r : rt.trip.requests)
                assigned_requests.insert(r);
        }

        cout << "[CTA] Greedy assigned " << result.size() << " trips" << endl;
        return result;
    }
}

} // namespace cta
