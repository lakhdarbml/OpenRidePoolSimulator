/*
 * Shareability Decomposition Engine — Phase 1 Implementation.
 *
 * This file implements the core novelty of the thesis: demand-adaptive
 * shareability decomposition using Louvain community detection on
 * SF-weighted graphs with adaptive temporal batching.
 *
 * Reference: Phase 1 Detailed Report (Chapter 3.1)
 */

#include "shareability.hpp"
#include "settings.hpp"

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <set>
#include <unordered_map>

using namespace std;

namespace shareability
{

// ═══════════════════════════════════════════════════════════════════════════
// 1. SHAREABILITY FUNCTION (SF) COMPUTATION
// ═══════════════════════════════════════════════════════════════════════════

/*
 * Compute the Shareability Function SF(r1, r2).
 *
 * We evaluate 4 routing states (2 pickup orderings × 2 dropoff orderings):
 *
 *   State 1: o1 → o2 → d1 → d2   (pick r1 first, drop r1 first)
 *   State 2: o1 → o2 → d2 → d1   (pick r1 first, drop r2 first)
 *   State 3: o2 → o1 → d1 → d2   (pick r2 first, drop r1 first)
 *   State 4: o2 → o1 → d2 → d1   (pick r2 first, drop r2 first)
 *
 * For each state, the SF is the maximum additional detour any passenger
 * experiences compared to their direct trip. We take the minimum SF
 * across all feasible states.
 */
double compute_sf(Request const& r1, Request const& r2,
                  Network const& network, int max_detour)
{
    int o1 = r1.origin, d1 = r1.destination;
    int o2 = r2.origin, d2 = r2.destination;

    double direct1 = network.get_time(o1, d1);
    double direct2 = network.get_time(o2, d2);

    if (direct1 <= 0 || direct2 <= 0)
        return numeric_limits<double>::infinity();

    double best_sf = numeric_limits<double>::infinity();

    // Helper: evaluate one routing state and return its SF value
    auto evaluate_state = [&](int p1, int p2, int dp1, int dp2,
                              double dir1, double dir2) -> double
    {
        // Travel times along the route segments
        double t_p1_p2  = network.get_time(p1, p2);
        double t_p2_dp1 = network.get_time(p2, dp1);
        double t_dp1_dp2 = network.get_time(dp1, dp2);

        // Total route time for each passenger
        // Passenger picked up at p1: rides from p1 to their dropoff
        // Passenger picked up at p2: rides from p2 to their dropoff
        double ride1, ride2;

        if (dp1 == d1) {
            // First drop is r1's destination
            ride1 = t_p1_p2 + t_p2_dp1;        // r1 rides: p1→p2→d1
            ride2 = t_p2_dp1 + t_dp1_dp2;      // r2 rides: p2→d1→d2 (if dp2==d2)
            if (dp2 != d2) {
                ride2 = t_p1_p2 + t_p2_dp1 + t_dp1_dp2; // r2 rides full
            }
        } else {
            // First drop is r2's destination
            ride2 = t_p1_p2 + t_p2_dp1;        // r2 rides: ...→p2→d2
            ride1 = t_p2_dp1 + t_dp1_dp2;      // r1 rides: ...→d2→d1 (if dp2==d1)
            if (dp2 != d1) {
                ride1 = t_p1_p2 + t_p2_dp1 + t_dp1_dp2;
            }
        }

        // Detour for each passenger
        double detour1 = ride1 - dir1;
        double detour2 = ride2 - dir2;

        // SF = max detour experienced by any passenger
        double sf = max(detour1, detour2);

        // Feasibility: neither passenger exceeds max_detour
        if (detour1 > max_detour || detour2 > max_detour)
            return numeric_limits<double>::infinity();

        return sf;
    };

    // State 1: o1 → o2 → d1 → d2
    best_sf = min(best_sf, evaluate_state(o1, o2, d1, d2, direct1, direct2));

    // State 2: o1 → o2 → d2 → d1
    best_sf = min(best_sf, evaluate_state(o1, o2, d2, d1, direct1, direct2));

    // State 3: o2 → o1 → d1 → d2
    best_sf = min(best_sf, evaluate_state(o2, o1, d1, d2, direct1, direct2));

    // State 4: o2 → o1 → d2 → d1
    best_sf = min(best_sf, evaluate_state(o2, o1, d2, d1, direct1, direct2));

    return best_sf;
}


// ═══════════════════════════════════════════════════════════════════════════
// 2. SHAREABILITY GRAPH CONSTRUCTION
// ═══════════════════════════════════════════════════════════════════════════

std::vector<ShareabilityEdge> build_graph(
    std::vector<Request*> const& requests,
    Network const& network,
    Phase1Config const& config,
    int max_detour)
{
    int N = requests.size();
    vector<ShareabilityEdge> edges;

    cout << "[Phase1] Building shareability graph for " << N << " requests..." << endl;

    for (int i = 0; i < N; i++)
    {
        for (int j = i + 1; j < N; j++)
        {
            // Temporal pre-filter: skip pairs with distant entry times
            double dt = abs(requests[i]->entry_time - requests[j]->entry_time);
            if (dt > config.temporal_window)
                continue;

            // Spatial pre-filter: if origins are too far, skip
            double origin_dist = network.get_time(requests[i]->origin, requests[j]->origin);
            if (origin_dist > config.sf_threshold * 2)
                continue;

            // Compute SF (shareability function — lower is better)
            double sf = compute_sf(*requests[i], *requests[j], network, max_detour);

            // Add edge if SF < δ
            if (sf < config.sf_threshold)
            {
                // Base weight: how much slack remains under the threshold
                double base_weight = config.sf_threshold - sf;

                // Geographic compactness bonus (Improvement 1):
                // Requests with nearby origins get a weight boost proportional to
                // how close they are. This makes Louvain prefer forming compact
                // clusters that reduce vehicle pickup travel distance.
                // geo_bonus ∈ [0, 0.5 × base_weight]: max at origin_dist=0.
                double geo_fraction = 1.0 - (origin_dist / (config.sf_threshold * 2.0));
                geo_fraction = max(0.0, min(1.0, geo_fraction));
                double geo_bonus = 0.5 * base_weight * geo_fraction;

                double weight = base_weight + geo_bonus;
                edges.push_back({i, j, sf, weight});
            }
        }
    }

    cout << "[Phase1] Built shareability graph: " << N << " nodes, "
         << edges.size() << " edges" << endl;

    return edges;
}


// ═══════════════════════════════════════════════════════════════════════════
// 3. LOUVAIN COMMUNITY DETECTION
// ═══════════════════════════════════════════════════════════════════════════

/*
 * Weighted Louvain algorithm implementation.
 *
 * Phase I:  Local moves — each node moves to the community that maximizes
 *           the weighted modularity gain ΔQ.
 * Phase II: Network aggregation — communities become super-nodes.
 * Repeat until no improvement.
 *
 * Modularity: Q = (1/2m) Σ_{ij} [A_{ij} - k_i*k_j/(2m)] δ(c_i, c_j)
 *
 * ΔQ for moving node i from community a to community b:
 *   ΔQ = [Σ_in(b) + 2k_i,in(b)] / 2m - [(Σ_tot(b) + k_i) / 2m]^2
 *      - [Σ_in(b) / 2m - (Σ_tot(b) / 2m)^2 - (k_i / 2m)^2 ]
 *      + (same for removing from a)
 */
std::vector<int> louvain_partition(
    int num_nodes,
    std::vector<ShareabilityEdge> const& edges)
{
    if (num_nodes == 0)
        return {};

    // Handle isolated nodes — each gets its own community
    if (edges.empty())
    {
        vector<int> labels(num_nodes);
        iota(labels.begin(), labels.end(), 0);
        return labels;
    }

    // Build adjacency list with weights
    // adj[i] = list of (neighbor, weight)
    vector<vector<pair<int,double>>> adj(num_nodes);
    for (auto const& e : edges)
    {
        adj[e.r1_idx].push_back({e.r2_idx, e.weight});
        adj[e.r2_idx].push_back({e.r1_idx, e.weight});
    }

    // Compute total edge weight (2m) and node strengths (k_i)
    double m2 = 0.0;  // 2m
    vector<double> k(num_nodes, 0.0);  // weighted degree
    for (auto const& e : edges)
    {
        m2 += 2.0 * e.weight;
        k[e.r1_idx] += e.weight;
        k[e.r2_idx] += e.weight;
    }

    if (m2 == 0.0)
    {
        vector<int> labels(num_nodes);
        iota(labels.begin(), labels.end(), 0);
        return labels;
    }

    // Initialize: each node in its own community
    vector<int> community(num_nodes);
    iota(community.begin(), community.end(), 0);

    // Σ_tot[c] = sum of weighted degrees of nodes in community c
    // Σ_in[c]  = sum of edge weights within community c
    unordered_map<int, double> sigma_tot;
    unordered_map<int, double> sigma_in;
    for (int i = 0; i < num_nodes; i++)
    {
        sigma_tot[i] = k[i];
        sigma_in[i]  = 0.0;
    }

    // ─── Phase I: Local moves ───────────────────────────────────────────
    bool improved = true;
    int max_iterations = 20;
    int iter = 0;

    // Random ordering for node visits
    vector<int> order(num_nodes);
    iota(order.begin(), order.end(), 0);
    mt19937 rng(LOUVAIN_SEED);

    while (improved && iter < max_iterations)
    {
        improved = false;
        iter++;
        shuffle(order.begin(), order.end(), rng);

        for (int node : order)
        {
            int current_comm = community[node];

            // Compute k_i,in for all neighboring communities
            unordered_map<int, double> k_i_in;  // community → sum of edge weights to node
            for (auto const& [nbr, w] : adj[node])
                k_i_in[community[nbr]] += w;

            // Remove node from its current community
            sigma_tot[current_comm] -= k[node];
            double k_i_in_current = k_i_in.count(current_comm) ? k_i_in[current_comm] : 0.0;
            sigma_in[current_comm] -= 2.0 * k_i_in_current;

            // Find best community to move to
            int best_comm = current_comm;
            double best_dq = 0.0;

            for (auto const& [comm, ki_in_comm] : k_i_in)
            {
                // ΔQ = ki_in_comm / m - k[node] * sigma_tot[comm] / (m * m)
                // (simplified Louvain ΔQ formula)
                double dq = ki_in_comm / m2 - k[node] * sigma_tot[comm] / (m2 * m2 / 2.0);

                if (dq > best_dq)
                {
                    best_dq = dq;
                    best_comm = comm;
                }
            }

            // Also consider staying removed (as a singleton)
            // This is automatically handled since best_dq starts at 0

            // Move node to best community
            community[node] = best_comm;
            sigma_tot[best_comm] += k[node];
            double k_i_in_best = k_i_in.count(best_comm) ? k_i_in[best_comm] : 0.0;
            sigma_in[best_comm] += 2.0 * k_i_in_best;

            if (best_comm != current_comm)
                improved = true;
        }
    }

    // ─── Renumber communities to be contiguous ──────────────────────────
    map<int, int> comm_map;
    int next_id = 0;
    for (int i = 0; i < num_nodes; i++)
    {
        if (comm_map.find(community[i]) == comm_map.end())
            comm_map[community[i]] = next_id++;
        community[i] = comm_map[community[i]];
    }

    int num_comms = next_id;
    cout << "[Phase1] Louvain detected " << num_comms << " communities in "
         << iter << " iterations" << endl;

    return community;
}


// ═══════════════════════════════════════════════════════════════════════════
// 4. CLUSTER SIZE ENFORCEMENT (GEOGRAPHIC BISECTION)
// ═══════════════════════════════════════════════════════════════════════════

void enforce_size_constraints(
    std::vector<Cluster>& clusters,
    int cluster_max)
{
    vector<Cluster> result;
    int next_id = 0;

    for (auto& cluster : clusters)
    {
        if ((int)cluster.requests.size() <= cluster_max)
        {
            cluster.id = next_id++;
            result.push_back(cluster);
            continue;
        }

        // Split oversized cluster via geographic bisection
        // Choose axis with greater spread (longitude vs latitude)
        double min_lon = 1e18, max_lon = -1e18;
        double min_lat = 1e18, max_lat = -1e18;
        for (auto* r : cluster.requests)
        {
            min_lon = min(min_lon, r->origin_longitude);
            max_lon = max(max_lon, r->origin_longitude);
            min_lat = min(min_lat, r->origin_latitude);
            max_lat = max(max_lat, r->origin_latitude);
        }

        bool split_on_longitude = (max_lon - min_lon) >= (max_lat - min_lat);

        // Sort by chosen axis
        if (split_on_longitude)
            sort(cluster.requests.begin(), cluster.requests.end(),
                 [](Request* a, Request* b) { return a->origin_longitude < b->origin_longitude; });
        else
            sort(cluster.requests.begin(), cluster.requests.end(),
                 [](Request* a, Request* b) { return a->origin_latitude < b->origin_latitude; });

        // Split at median
        int mid = cluster.requests.size() / 2;

        Cluster left, right;
        left.id = next_id++;
        right.id = next_id++;
        left.requests.assign(cluster.requests.begin(), cluster.requests.begin() + mid);
        right.requests.assign(cluster.requests.begin() + mid, cluster.requests.end());

        // Recursively enforce on sub-clusters
        vector<Cluster> sub = {left, right};
        enforce_size_constraints(sub, cluster_max);
        for (auto& s : sub)
        {
            s.id = next_id++;
            result.push_back(s);
        }
    }

    clusters = result;

    // Re-number IDs contiguously
    for (int i = 0; i < (int)clusters.size(); i++)
        clusters[i].id = i;
}


// ═══════════════════════════════════════════════════════════════════════════
// 5. VEHICLE-TO-CLUSTER ASSIGNMENT
// ═══════════════════════════════════════════════════════════════════════════

void assign_vehicles(
    std::vector<Cluster>& clusters,
    std::vector<Vehicle*> const& vehicles,
    Network const& network)
{
    if (clusters.empty())
        return;

    // Clear existing vehicle assignments
    for (auto& c : clusters)
        c.vehicles.clear();

    // Compute cluster centroids (using average origin node travel time)
    // For each cluster, pick the "centroid" as the request origin closest
    // to the average of all origins.
    vector<int> centroid_nodes(clusters.size());
    for (int ci = 0; ci < (int)clusters.size(); ci++)
    {
        if (clusters[ci].requests.empty())
        {
            centroid_nodes[ci] = 0;
            continue;
        }

        // Use the first request's origin as initial centroid estimate,
        // then find the origin with minimum total distance to all others.
        int best_node = clusters[ci].requests[0]->origin;
        double best_total = numeric_limits<double>::max();

        // For efficiency, sample up to 10 candidate centroids
        int sample_size = min((int)clusters[ci].requests.size(), 10);
        for (int s = 0; s < sample_size; s++)
        {
            int candidate = clusters[ci].requests[s]->origin;
            double total = 0;
            for (auto* r : clusters[ci].requests)
                total += network.get_time(candidate, r->origin);
            if (total < best_total)
            {
                best_total = total;
                best_node = candidate;
            }
        }
        centroid_nodes[ci] = best_node;
    }

    // Assign each vehicle to nearest cluster (based on nearest request origin)
    for (auto* v : vehicles)
    {
        // Vehicles with pending requests: MUST be assigned to the cluster containing their pending request
        if (!v->pending_requests.empty())
        {
            Request* pending_r = v->pending_requests[0];
            int best_ci = -1;
            for (int ci = 0; ci < (int)clusters.size(); ci++)
            {
                for (auto* r : clusters[ci].requests)
                {
                    if (r == pending_r)
                    {
                        best_ci = ci;
                        break;
                    }
                }
                if (best_ci != -1) break;
            }
            if (best_ci != -1)
            {
                clusters[best_ci].vehicles.push_back(v);
                continue;
            }
            // Fallback (should theoretically never happen if all pending requests are passed to decompose)
        }

        // Idle vehicles (or fallback): demand-weighted cluster assignment (Improvement 2).
        // Score each cluster by balancing proximity and under-service ratio.
        // A cluster with many requests but few vehicles assigned so far scores higher.
        int best_ci = 0;
        double best_score = -1.0;
        for (int ci = 0; ci < (int)clusters.size(); ci++)
        {
            if (clusters[ci].requests.empty()) continue;

            // Proximity: time to nearest request origin in this cluster
            double min_dist = numeric_limits<double>::max();
            for (auto* r : clusters[ci].requests)
            {
                double d = network.get_time(v->node, r->origin);
                if (d < min_dist) min_dist = d;
            }

            // Demand weight: requests per vehicle already assigned
            // More requests per vehicle → cluster needs more vehicles
            double assigned_v = max(1.0, (double)clusters[ci].vehicles.size());
            double demand_ratio = (double)clusters[ci].requests.size() / assigned_v;

            // Score: high demand_ratio and low distance are both good.
            // Normalize distance by sf_threshold to keep dimensionless.
            double proximity_score = 1.0 / (1.0 + min_dist / 300.0);
            double score = demand_ratio * proximity_score;

            if (score > best_score)
            {
                best_score = score;
                best_ci = ci;
            }
        }
        clusters[best_ci].vehicles.push_back(v);

    }

    // Log assignment statistics
    for (auto const& c : clusters)
        cout << "[Phase1] Cluster " << c.id << ": "
             << c.requests.size() << " requests, "
             << c.vehicles.size() << " vehicles" << endl;
}


// ═══════════════════════════════════════════════════════════════════════════
// 6. ADAPTIVE EPOCH COMPUTATION
// ═══════════════════════════════════════════════════════════════════════════

void compute_adaptive_epochs(
    std::vector<Cluster>& clusters,
    Phase1Config const& config)
{
    for (auto& c : clusters)
    {
        // Update arrival rate using EMA
        double current_rate = (double)c.requests.size();
        if (c.prev_arrival_rate <= 0)
            c.arrival_rate = current_rate;
        else
            c.arrival_rate = config.ema_alpha * current_rate
                           + (1.0 - config.ema_alpha) * c.prev_arrival_rate;

        // Compute adaptive epoch length
        if (c.arrival_rate > 0)
            c.epoch_length = config.cluster_target / c.arrival_rate;
        else
            c.epoch_length = config.epoch_max;

        // Clip to [Δt_min, Δt_max]
        c.epoch_length = max(config.epoch_min, min(config.epoch_max, c.epoch_length));

        // Store for next EMA update
        c.prev_arrival_rate = c.arrival_rate;
    }
}


// ═══════════════════════════════════════════════════════════════════════════
// 7. FULL PHASE 1 PIPELINE
// ═══════════════════════════════════════════════════════════════════════════

std::vector<Cluster> decompose(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config,
    int max_detour)
{
    cout << "\n[Phase1] ════════════════════════════════════════════════════" << endl;
    cout << "[Phase1] Shareability Decomposition — " << requests.size()
         << " requests, " << vehicles.size() << " vehicles" << endl;

    // Handle edge cases
    if (requests.empty())
        return {};

    if (requests.size() <= (size_t)config.cluster_max)
    {
        // All requests fit in one cluster — no decomposition needed
        Cluster single;
        single.id = 0;
        single.requests = requests;
        single.vehicles = vector<Vehicle*>(vehicles.begin(), vehicles.end());
        single.epoch_length = config.epoch_max;
        single.arrival_rate = requests.size();
        single.prev_arrival_rate = 0;
        vector<Cluster> result = {single};
        compute_adaptive_epochs(result, config);
        cout << "[Phase1] Single cluster (small batch)" << endl;
        return result;
    }

    // Step 1: Build shareability graph
    auto edges = build_graph(requests, network, config, max_detour);

    // Step 2: Louvain community detection
    auto labels = louvain_partition(requests.size(), edges);

    // Step 3: Convert labels to Cluster objects
    int num_communities = *max_element(labels.begin(), labels.end()) + 1;
    vector<Cluster> clusters(num_communities);
    for (int i = 0; i < num_communities; i++)
    {
        clusters[i].id = i;
        clusters[i].arrival_rate = 0;
        clusters[i].prev_arrival_rate = 0;
        clusters[i].epoch_length = config.epoch_max;
    }

    for (int i = 0; i < (int)requests.size(); i++)
        clusters[labels[i]].requests.push_back(requests[i]);

    // Remove empty clusters
    clusters.erase(
        remove_if(clusters.begin(), clusters.end(),
                   [](Cluster const& c) { return c.requests.empty(); }),
        clusters.end());

    // Step 4: Enforce cluster size constraints
    enforce_size_constraints(clusters, config.cluster_max);

    // Step 5: Assign vehicles to clusters
    assign_vehicles(clusters, vehicles, network);

    // Step 6: Compute adaptive epochs
    compute_adaptive_epochs(clusters, config);

    cout << "[Phase1] Decomposition complete: " << clusters.size() << " clusters" << endl;
    cout << "[Phase1] ════════════════════════════════════════════════════\n" << endl;

    return clusters;
}

} // namespace shareability
