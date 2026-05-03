/*
 * The MIT License
 *
 * Copyright 2018 Vindula Jayawardana and Matthew Zalesak.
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
 
#ifndef REBALANCE_HPP
#define REBALANCE_HPP

#include "network.hpp"
#include "request.hpp"
#include "trip.hpp"
#include "vehicle.hpp"

#include <map>
#include <vector>

namespace rebalance
{
std::map<Vehicle*, Trip> make_rebalance(
        std::map<Vehicle*,Trip> const & assigned_trips,
        std::vector<Vehicle*> & active_vehicles,
        std::vector<Request*> & active_requests,
        std::map<Vehicle*,Request> & dummy_request_store,
        Network const & network);

/*
 * Cluster-aware rebalancing.
 *
 * Instead of dispatching idle vehicles globally, this rebalances
 * within cluster boundaries:
 *   1. Each idle vehicle is matched to unserved requests in its cluster
 *   2. Cross-cluster rebalancing only for the global surplus/deficit
 *   3. Vehicles are biased toward cluster centroids to anticipate demand
 *
 * This preserves the decomposition structure and reduces next-epoch
 * vehicle-to-cluster reassignment disruptions.
 */
std::map<Vehicle*, Trip> make_cluster_rebalance(
        std::map<Vehicle*,Trip> const & assigned_trips,
        std::vector<Vehicle*> & active_vehicles,
        std::vector<Request*> & active_requests,
        std::map<Vehicle*,Request> & dummy_request_store,
        Network const & network,
        std::vector<struct Cluster> const & clusters);
}
 
#endif /* REBALANCE_HPP */
