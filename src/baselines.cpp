/*
 * Baseline and Ablation Decomposition Strategies — Implementation.
 *
 * B2: Geographic Grid
 * A3: K-Means Clustering
 * B3: Greedy Nearest-Vehicle Insertion
 */

#include "baselines.hpp"
#include "routeplanner.hpp"
#include "settings.hpp"

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <set>

using namespace std;

namespace baselines
{

// ═══════════════════════════════════════════════════════════════════════════
// B2: GEOGRAPHIC GRID DECOMPOSITION
// ═══════════════════════════════════════════════════════════════════════════

std::vector<Cluster> geographic_grid(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config)
{
    cout << "\n[B2-Grid] ═══════════════════════════════════════════════════" << endl;
    cout << "[B2-Grid] Geographic Grid Decomposition — " << requests.size()
         << " requests" << endl;

    if (requests.empty())
        return {};

    // Find bounding box of all request origins
    double min_lon = 1e18, max_lon = -1e18;
    double min_lat = 1e18, max_lat = -1e18;
    for (auto* r : requests)
    {
        min_lon = min(min_lon, r->origin_longitude);
        max_lon = max(max_lon, r->origin_longitude);
        min_lat = min(min_lat, r->origin_latitude);
        max_lat = max(max_lat, r->origin_latitude);
    }

    // Add small buffer to avoid edge effects
    double lon_range = max_lon - min_lon + 1e-6;
    double lat_range = max_lat - min_lat + 1e-6;

    // Fixed 4×4 grid covering the bounding box (reproducible across epochs)
    int grid_rows = 4;
    int grid_cols = 4;

    cout << "[B2-Grid] Grid: " << grid_rows << " × " << grid_cols
         << " = " << grid_rows * grid_cols << " cells" << endl;

    // Assign requests to grid cells
    int num_cells = grid_rows * grid_cols;
    vector<Cluster> clusters(num_cells);
    for (int i = 0; i < num_cells; i++)
    {
        clusters[i].id = i;
        clusters[i].arrival_rate = 0;
        clusters[i].prev_arrival_rate = 0;
        clusters[i].epoch_length = config.epoch_max;
    }

    double cell_width = lon_range / grid_cols;
    double cell_height = lat_range / grid_rows;

    for (auto* r : requests)
    {
        int col = min(grid_cols - 1, (int)((r->origin_longitude - min_lon) / cell_width));
        int row = min(grid_rows - 1, (int)((r->origin_latitude - min_lat) / cell_height));
        int cell = row * grid_cols + col;
        clusters[cell].requests.push_back(r);
    }

    // Remove empty clusters
    clusters.erase(
        remove_if(clusters.begin(), clusters.end(),
                   [](Cluster const& c) { return c.requests.empty(); }),
        clusters.end());

    // Re-number
    for (int i = 0; i < (int)clusters.size(); i++)
        clusters[i].id = i;

    // Assign vehicles and compute epochs (reuse Phase 1 functions)
    shareability::assign_vehicles(clusters, vehicles, network);
    shareability::compute_adaptive_epochs(clusters, config);

    cout << "[B2-Grid] Result: " << clusters.size() << " non-empty cells" << endl;
    for (auto const& c : clusters)
        cout << "[B2-Grid]   Cell " << c.id << ": " << c.requests.size()
             << " reqs, " << c.vehicles.size() << " vehs" << endl;
    cout << "[B2-Grid] ═══════════════════════════════════════════════════\n" << endl;

    return clusters;
}


// ═══════════════════════════════════════════════════════════════════════════
// A3: K-MEANS CLUSTERING
// ═══════════════════════════════════════════════════════════════════════════

std::vector<Cluster> kmeans_clustering(
    std::vector<Request*> const& requests,
    std::vector<Vehicle*> const& vehicles,
    Network const& network,
    Phase1Config const& config)
{
    cout << "\n[A3-KMeans] ═════════════════════════════════════════════════" << endl;
    cout << "[A3-KMeans] K-Means Clustering — " << requests.size()
         << " requests" << endl;

    if (requests.empty())
        return {};

    int N = requests.size();
    int K = max(1, (int)ceil((double)N / config.cluster_target));
    K = min(K, N);  // Can't have more clusters than requests

    cout << "[A3-KMeans] K = " << K << " clusters (target "
         << config.cluster_target << " per cluster)" << endl;

    // Initialize centroids using K-Means++ seeding
    vector<double> cx(K), cy(K);  // centroid coordinates (lon, lat)
    mt19937 rng(42);

    // First centroid: random request
    uniform_int_distribution<int> dist(0, N - 1);
    int first = dist(rng);
    cx[0] = requests[first]->origin_longitude;
    cy[0] = requests[first]->origin_latitude;

    // Remaining centroids: K-Means++ (farthest-point seeding)
    for (int c = 1; c < K; c++)
    {
        vector<double> min_dist(N, numeric_limits<double>::max());
        for (int i = 0; i < N; i++)
        {
            double rx = requests[i]->origin_longitude;
            double ry = requests[i]->origin_latitude;
            for (int j = 0; j < c; j++)
            {
                double d = (rx - cx[j]) * (rx - cx[j]) + (ry - cy[j]) * (ry - cy[j]);
                min_dist[i] = min(min_dist[i], d);
            }
        }

        // Sample proportional to distance^2
        double total = accumulate(min_dist.begin(), min_dist.end(), 0.0);
        uniform_real_distribution<double> rdist(0.0, total);
        double r = rdist(rng);
        double cumsum = 0;
        int chosen = 0;
        for (int i = 0; i < N; i++)
        {
            cumsum += min_dist[i];
            if (cumsum >= r) { chosen = i; break; }
        }
        cx[c] = requests[chosen]->origin_longitude;
        cy[c] = requests[chosen]->origin_latitude;
    }

    // Lloyd's iterations
    vector<int> labels(N, 0);
    int max_iter = 50;

    for (int iter = 0; iter < max_iter; iter++)
    {
        bool changed = false;

        // Assignment step
        for (int i = 0; i < N; i++)
        {
            double rx = requests[i]->origin_longitude;
            double ry = requests[i]->origin_latitude;
            double best_dist = numeric_limits<double>::max();
            int best_c = 0;

            for (int c = 0; c < K; c++)
            {
                double d = (rx - cx[c]) * (rx - cx[c]) + (ry - cy[c]) * (ry - cy[c]);
                if (d < best_dist)
                {
                    best_dist = d;
                    best_c = c;
                }
            }

            if (labels[i] != best_c)
            {
                labels[i] = best_c;
                changed = true;
            }
        }

        if (!changed)
        {
            cout << "[A3-KMeans] Converged in " << iter + 1 << " iterations" << endl;
            break;
        }

        // Update step
        vector<int> count(K, 0);
        fill(cx.begin(), cx.end(), 0.0);
        fill(cy.begin(), cy.end(), 0.0);

        for (int i = 0; i < N; i++)
        {
            cx[labels[i]] += requests[i]->origin_longitude;
            cy[labels[i]] += requests[i]->origin_latitude;
            count[labels[i]]++;
        }

        for (int c = 0; c < K; c++)
        {
            if (count[c] > 0)
            {
                cx[c] /= count[c];
                cy[c] /= count[c];
            }
        }
    }

    // Build clusters from labels
    vector<Cluster> clusters(K);
    for (int c = 0; c < K; c++)
    {
        clusters[c].id = c;
        clusters[c].arrival_rate = 0;
        clusters[c].prev_arrival_rate = 0;
        clusters[c].epoch_length = config.epoch_max;
    }

    for (int i = 0; i < N; i++)
        clusters[labels[i]].requests.push_back(requests[i]);

    // Remove empty clusters
    clusters.erase(
        remove_if(clusters.begin(), clusters.end(),
                   [](Cluster const& c) { return c.requests.empty(); }),
        clusters.end());

    // Enforce size constraints (reuse Phase 1 function)
    shareability::enforce_size_constraints(clusters, config.cluster_max);

    // Assign vehicles and compute epochs
    shareability::assign_vehicles(clusters, vehicles, network);
    shareability::compute_adaptive_epochs(clusters, config);

    cout << "[A3-KMeans] Result: " << clusters.size() << " clusters" << endl;
    cout << "[A3-KMeans] ═════════════════════════════════════════════════\n" << endl;

    return clusters;
}


// ═══════════════════════════════════════════════════════════════════════════
// B3: GREEDY NEAREST-VEHICLE INSERTION (NO POOLING)
// ═══════════════════════════════════════════════════════════════════════════

std::map<Vehicle*, Trip> greedy_insertion(
    std::vector<Vehicle*> const& vehicles,
    std::vector<Request*> const& requests,
    Network const& network,
    int time)
{
    cout << "\n[B3-Greedy] ═════════════════════════════════════════════════" << endl;
    cout << "[B3-Greedy] Greedy Nearest-Vehicle Insertion — "
         << requests.size() << " requests, "
         << vehicles.size() << " vehicles" << endl;

    map<Vehicle*, Trip> assignments;
    set<Vehicle*> assigned_vehicles;

    // Sort requests by entry time (earliest first)
    vector<Request*> sorted_requests = requests;
    sort(sorted_requests.begin(), sorted_requests.end(),
         [](Request* a, Request* b) { return a->entry_time < b->entry_time; });

    int assigned_count = 0;
    for (auto* r : sorted_requests)
    {
        if (r->assigned)
            continue;

        // Find nearest idle vehicle
        Vehicle* best_v = nullptr;
        double best_dist = numeric_limits<double>::max();

        for (auto* v : vehicles)
        {
            // Skip busy vehicles or already assigned ones
            if (assigned_vehicles.count(v))
                continue;
            if (!v->passengers.empty())
                continue;
            if (!v->pending_requests.empty())
                continue;

            double dist = network.get_vehicle_time(*v, r->origin);

            // Check feasibility: can arrive before latest boarding?
            if (time + dist > r->latest_boarding)
                continue;

            if (dist < best_dist)
            {
                best_dist = dist;
                best_v = v;
            }
        }

        if (best_v != nullptr)
        {
            // Create single-request trip
            vector<Request*> req_list = {r};
            auto result = routeplanner::travel(*best_v, req_list, STANDARD, network, time);

            if (result.first >= 0)
            {
                Trip trip {};
                trip.cost = result.first;
                trip.order_record = result.second;
                trip.requests = {r};
                assignments[best_v] = trip;
                assigned_vehicles.insert(best_v);
                assigned_count++;
            }
        }
    }

    cout << "[B3-Greedy] Assigned " << assigned_count << " / "
         << requests.size() << " requests" << endl;
    cout << "[B3-Greedy] ═════════════════════════════════════════════════\n" << endl;

    return assignments;
}

} // namespace baselines
