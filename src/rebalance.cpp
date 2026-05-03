/*
 * The MIT License
 *
 * Copyright 2018 Vindula Jayawardana and Matthew Zalesak.
 * Modified 2026: Replaced MOSEK with HiGHS (open-source MIP solver).
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */

#include "cluster.hpp"
#include "rebalance.hpp"
#include "routeplanner.hpp"
#include "settings.hpp"

#include <Highs.h>
#include <set>
#include <iostream>

using namespace std;

namespace rebalance
{

/*
 * Rebalancing LP using HiGHS.
 *
 * Variables: x[v*R + r] in {0,1} — assign idle vehicle v to unserved request r
 *
 * Objective: min sum_{v,r} cost(v,r) * x[v,r]
 *
 * Constraints:
 *   1. Total assignments = min(R, V)
 *   2. Each vehicle assigned at most once:  sum_r x[v,r] <= 1
 *   3. Each request assigned at most once:  sum_v x[v,r] <= 1
 */
map<Vehicle*,Trip> rebalance_matching_lp(
        map<Vehicle*,vector<Trip>> const & trips_map, vector<Request*> const & requests)
{
    if (trips_map.size() == 0)
        return map<Vehicle*,Trip>();

    int R = requests.size(), V = trips_map.size();
    int match_count = min(R, V);
    int numVars = V * R;

    cout << "R = " << R << ", V = " << V << endl;

    // Build cost matrix
    vector<double> costs(numVars, 0.0);
    {
        int v = 0;
        for (auto &vehicle_to_trips : trips_map)
        {
            vector<Trip> trips_list = vehicle_to_trips.second;
            for (int r = 0; r < R; r++)
                costs[v * R + r] = trips_list[r].cost;
            v++;
        }
    }

    // ─── Build HiGHS model ──────────────────────────────────────────────
    Highs highs;
    highs.setOptionValue("output_flag", false);
    highs.setOptionValue("time_limit", 20.0);
    highs.setOptionValue("mip_rel_gap", 1e-1);

    // Add columns: binary variables with costs
    vector<double> col_lower(numVars, 0.0);
    vector<double> col_upper(numVars, 1.0);
    highs.addCols(numVars, costs.data(), col_lower.data(), col_upper.data(),
                  0, nullptr, nullptr, nullptr);

    // Set all variables as integer (binary)
    for (int i = 0; i < numVars; i++)
        highs.changeColIntegrality(i, HighsVarType::kInteger);

    // Constraint 1: total assignments = match_count
    {
        vector<int> indices(numVars);
        vector<double> values(numVars, 1.0);
        for (int i = 0; i < numVars; i++)
            indices[i] = i;
        highs.addRow((double)match_count, (double)match_count,
                     numVars, indices.data(), values.data());
    }

    // Constraint 2: each vehicle assigned at most once (sum over r)
    for (int v = 0; v < V; v++)
    {
        vector<int> indices(R);
        vector<double> values(R, 1.0);
        for (int r = 0; r < R; r++)
            indices[r] = v * R + r;
        highs.addRow(-kHighsInf, 1.0, R, indices.data(), values.data());
    }

    // Constraint 3: each request assigned at most once (sum over v)
    for (int r = 0; r < R; r++)
    {
        vector<int> indices(V);
        vector<double> values(V, 1.0);
        for (int v = 0; v < V; v++)
            indices[v] = v * R + r;
        highs.addRow(-kHighsInf, 1.0, V, indices.data(), values.data());
    }

    // ─── Solve ──────────────────────────────────────────────────────────
    highs.run();

    const vector<double>& solution = highs.getSolution().col_value;

    vector<int> decision(numVars);
    for (int i = 0; i < numVars; i++)
        decision[i] = (solution[i] > 0.5) ? 1 : 0;

    // Build result
    map<Vehicle*,Trip> rebalancing_trips;
    int count = 0;
    for (auto & x : trips_map)
    {
        Vehicle* v = x.first;
        vector<Trip> const* trips = &x.second;

        for (int r = 0; r < (int)trips->size(); r++)
            if (decision[r + count] > 0.5)
            {
                rebalancing_trips[v] = (*trips)[r];
                break;
            }

        count += trips->size();
    }

    return rebalancing_trips;
}

map<Vehicle*, vector<Trip>> make_rebalance_trips(vector<Vehicle*> & unassigned_vehicles,
        vector<Request*> & unassigned_requests, Network const & network)
{
    map<Vehicle*, vector<Trip>> trip_list;
    for (Vehicle* v : unassigned_vehicles)
    {
        vector<Trip> trips;
        for (Request* r : unassigned_requests)
        {
            Trip t {};
            t.is_fake = true;
            t.requests.push_back(r);
            t.cost = network.get_vehicle_time(*v, r->origin);
            trips.push_back(t);
        }
        trip_list[v] = trips;
    }
    return trip_list;
}

map<Vehicle*,Trip> make_rebalance(
        map<Vehicle*,Trip> const & assigned_trips,
        vector<Vehicle*> & active_vehicles,
        vector<Request*> & active_requests,
        map<Vehicle*,Request> & dummy_request_store,
        Network const & network)
{
    // Compute unassigned vehicles [stopped, not allocated]
    vector<Vehicle*> unassigned_vehicles;
    for (Vehicle* v : active_vehicles)  // Unassigned vehicles have no passengers and no assignments.
        if (v->passengers.size() == 0 && !assigned_trips.count(v) && v->rebalance_target == -1)
            unassigned_vehicles.push_back(v);

    // Compute unassigned requests
    vector<Request*> unassigned_requests;
    {
        set<Request*> final_assigned_requests;
        for (auto & t : assigned_trips)
            for (Request* r : t.second.requests)
                final_assigned_requests.insert(r);

        for (Request* r : active_requests)
            if (!final_assigned_requests.count(r))
                unassigned_requests.push_back(r);

        for (Request* r : final_assigned_requests)  // For statistics collection.
            r->assigned = true;
    }

    map<Vehicle*, vector<Trip>> possible_trips;
    map<Vehicle*,Trip> rebalancing_trips;
    if (unassigned_vehicles.size() != 0 && unassigned_requests.size() != 0)
    {
        possible_trips = make_rebalance_trips(unassigned_vehicles, unassigned_requests, network);
        rebalancing_trips = rebalance_matching_lp(possible_trips, unassigned_requests);
    }

    // Rebalancing vehicles with no assignments should continue.
    for (auto v : active_vehicles)
    {
        int vid = v->id;
        if (v->passengers.size() == 0 && !assigned_trips.count(v) && v->rebalance_target != -1)
        {
            Request r {};
            r.id = -1;
            r.origin = v->rebalance_target;
            r.destination = v->rebalance_target;
            dummy_request_store[v] = r;
        }
    }
    for (auto & x : dummy_request_store)
    {
        Trip t {};
        t.is_fake = true;
        t.requests = {&x.second};
        rebalancing_trips[x.first] = t;
    }

    return rebalancing_trips;
}

// ═══════════════════════════════════════════════════════════════════════════
// CLUSTER-AWARE REBALANCING
// ═══════════════════════════════════════════════════════════════════════════

map<Vehicle*,Trip> make_cluster_rebalance(
        map<Vehicle*,Trip> const & assigned_trips,
        vector<Vehicle*> & active_vehicles,
        vector<Request*> & active_requests,
        map<Vehicle*,Request> & dummy_request_store,
        Network const & network,
        vector<Cluster> const & clusters)
{
    // ─── Step 1: Compute unassigned vehicles and requests globally ───
    set<Vehicle*> assigned_vehicle_set;
    set<Request*> assigned_request_set;
    for (auto & t : assigned_trips)
    {
        assigned_vehicle_set.insert(t.first);
        for (Request* r : t.second.requests)
        {
            assigned_request_set.insert(r);
            r->assigned = true;
        }
    }

    vector<Vehicle*> all_idle;
    for (Vehicle* v : active_vehicles)
        if (v->passengers.size() == 0 && !assigned_vehicle_set.count(v) && v->rebalance_target == -1)
            all_idle.push_back(v);

    vector<Request*> all_unserved;
    for (Request* r : active_requests)
        if (!assigned_request_set.count(r))
            all_unserved.push_back(r);

    if (all_idle.empty())
    {
        // Continue existing rebalancing targets
        map<Vehicle*,Trip> rb;
        for (auto v : active_vehicles)
        {
            if (v->passengers.size() == 0 && !assigned_vehicle_set.count(v) && v->rebalance_target != -1)
            {
                Request r {};
                r.id = -1;
                r.origin = v->rebalance_target;
                r.destination = v->rebalance_target;
                dummy_request_store[v] = r;
            }
        }
        for (auto & x : dummy_request_store)
        {
            Trip t {};
            t.is_fake = true;
            t.requests = {&x.second};
            rb[x.first] = t;
        }
        return rb;
    }

    cout << "[ClusterRebalance] " << all_idle.size() << " idle vehicles, "
         << all_unserved.size() << " unserved requests" << endl;

    // ─── Step 2: Build cluster membership maps ──────────────────────
    // Map each vehicle/request to its cluster ID
    map<Vehicle*, int> vehicle_cluster;
    map<Request*, int> request_cluster;
    for (auto const& c : clusters)
    {
        for (auto* v : c.vehicles)
            vehicle_cluster[v] = c.id;
        for (auto* r : c.requests)
            request_cluster[r] = c.id;
    }

    // ─── Step 3: Intra-cluster rebalancing ──────────────────────────
    // Match idle vehicles to unserved requests within same cluster
    map<Vehicle*,Trip> rebalancing_trips;
    set<Vehicle*> rebalanced_vehicles;
    set<Request*> rebalanced_requests;

    for (auto const& cluster : clusters)
    {
        // Collect idle vehicles in this cluster
        vector<Vehicle*> cluster_idle;
        for (auto* v : all_idle)
            if (vehicle_cluster.count(v) && vehicle_cluster[v] == cluster.id)
                cluster_idle.push_back(v);

        // Collect unserved requests in this cluster
        vector<Request*> cluster_unserved;
        for (auto* r : all_unserved)
            if (request_cluster.count(r) && request_cluster[r] == cluster.id)
                cluster_unserved.push_back(r);

        if (cluster_idle.empty() || cluster_unserved.empty())
            continue;

        // Run intra-cluster matching LP
        int match_count = min(cluster_idle.size(), cluster_unserved.size());
        if (match_count == 0)
            continue;

        // Simple greedy: match closest idle vehicle to each unserved request
        set<Vehicle*> used;
        for (auto* r : cluster_unserved)
        {
            Vehicle* best_v = nullptr;
            double best_cost = 1e18;

            for (auto* v : cluster_idle)
            {
                if (used.count(v)) continue;
                double cost = network.get_vehicle_time(*v, r->origin);
                if (cost < best_cost)
                {
                    best_cost = cost;
                    best_v = v;
                }
            }

            if (best_v != nullptr)
            {
                Request dummy {};
                dummy.id = -1;
                dummy.origin = r->origin;
                dummy.destination = r->origin;
                dummy_request_store[best_v] = dummy;

                Trip t {};
                t.is_fake = true;
                t.cost = best_cost;
                t.requests = {&dummy_request_store[best_v]};
                rebalancing_trips[best_v] = t;

                used.insert(best_v);
                rebalanced_vehicles.insert(best_v);
                rebalanced_requests.insert(r);
            }
        }
    }

    cout << "[ClusterRebalance] Intra-cluster: matched " << rebalanced_vehicles.size()
         << " vehicles" << endl;

    // ─── Step 4: Cross-cluster rebalancing ──────────────────────────
    // For remaining idle vehicles, send them to high-demand cluster centroids
    vector<Vehicle*> remaining_idle;
    for (auto* v : all_idle)
        if (!rebalanced_vehicles.count(v))
            remaining_idle.push_back(v);

    if (!remaining_idle.empty() && !clusters.empty())
    {
        // Compute cluster demand scores (unserved/total ratio × arrival_rate)
        struct ClusterDemand {
            int cluster_id;
            double score;
            int centroid_node;   // representative node for the cluster
        };

        vector<ClusterDemand> demands;
        for (auto const& c : clusters)
        {
            if (c.requests.empty()) continue;

            // Count unserved requests in this cluster
            int unserved_count = 0;
            for (auto* r : c.requests)
                if (!assigned_request_set.count(r) && !rebalanced_requests.count(r))
                    unserved_count++;

            if (unserved_count == 0) continue;

            // Demand score = unserved_count × (1 + arrival_rate)
            double score = unserved_count * (1.0 + c.arrival_rate);

            // Find centroid: pick the unserved request closest to mean position
            double mean_lon = 0, mean_lat = 0;
            for (auto* r : c.requests)
            {
                mean_lon += r->origin_longitude;
                mean_lat += r->origin_latitude;
            }
            mean_lon /= c.requests.size();
            mean_lat /= c.requests.size();

            // Find closest request origin to centroid
            int best_node = c.requests[0]->origin;
            double best_dist = 1e18;
            for (auto* r : c.requests)
            {
                double dx = r->origin_longitude - mean_lon;
                double dy = r->origin_latitude - mean_lat;
                double d = dx*dx + dy*dy;
                if (d < best_dist) {
                    best_dist = d;
                    best_node = r->origin;
                }
            }

            demands.push_back({c.id, score, best_node});
        }

        // Sort by demand score (highest first)
        sort(demands.begin(), demands.end(),
             [](ClusterDemand const& a, ClusterDemand const& b) {
                 return a.score > b.score;
             });

        // Distribute remaining idle vehicles proportionally to demand
        int vi = 0;
        for (auto const& d : demands)
        {
            if (vi >= (int)remaining_idle.size()) break;

            // Send ceil(score / total_score × remaining) vehicles to this cluster
            // Simplified: round-robin by demand
            Vehicle* v = remaining_idle[vi];

            Request dummy {};
            dummy.id = -1;
            dummy.origin = d.centroid_node;
            dummy.destination = d.centroid_node;
            dummy_request_store[v] = dummy;

            Trip t {};
            t.is_fake = true;
            t.cost = network.get_vehicle_time(*v, d.centroid_node);
            t.requests = {&dummy_request_store[v]};
            rebalancing_trips[v] = t;
            vi++;
        }

        // If more idle vehicles than demand clusters, cycle through demands
        while (vi < (int)remaining_idle.size() && !demands.empty())
        {
            int di = vi % demands.size();
            Vehicle* v = remaining_idle[vi];

            Request dummy {};
            dummy.id = -1;
            dummy.origin = demands[di].centroid_node;
            dummy.destination = demands[di].centroid_node;
            dummy_request_store[v] = dummy;

            Trip t {};
            t.is_fake = true;
            t.cost = network.get_vehicle_time(*v, demands[di].centroid_node);
            t.requests = {&dummy_request_store[v]};
            rebalancing_trips[v] = t;
            vi++;
        }

        cout << "[ClusterRebalance] Cross-cluster: dispatched " << vi
             << " vehicles to high-demand centroids" << endl;
    }

    // ─── Step 5: Continue existing rebalancing targets ──────────────
    for (auto v : active_vehicles)
    {
        if (v->passengers.size() == 0 && !assigned_vehicle_set.count(v)
            && !rebalancing_trips.count(v) && v->rebalance_target != -1)
        {
            Request r {};
            r.id = -1;
            r.origin = v->rebalance_target;
            r.destination = v->rebalance_target;
            dummy_request_store[v] = r;
        }
    }
    for (auto & x : dummy_request_store)
    {
        if (!rebalancing_trips.count(x.first))
        {
            Trip t {};
            t.is_fake = true;
            t.requests = {&x.second};
            rebalancing_trips[x.first] = t;
        }
    }

    return rebalancing_trips;
}

} // namespace rebalance
