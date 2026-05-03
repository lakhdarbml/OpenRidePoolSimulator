/*
 * Cluster data structure for the semi-centralized architecture.
 * Represents a partition of requests and vehicles produced by Phase 1.
 */

#ifndef CLUSTER_HPP
#define CLUSTER_HPP

#include "request.hpp"
#include "vehicle.hpp"

#include <vector>

struct Cluster
{
    int id;
    std::vector<Request*> requests;
    std::vector<Vehicle*> vehicles;

    // Adaptive epoch parameters
    double epoch_length;      // Δt_k in seconds
    double arrival_rate;      // λ_k — EMA-smoothed request arrival rate
    double prev_arrival_rate; // λ_k(e-1) for EMA update
};

#endif /* CLUSTER_HPP */
