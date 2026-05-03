/*
 * The MIT License
 *
 * Copyright 2020 Matthew Zalesak.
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

#include "algorithms/ilp_common.hpp"
#include "formatting.hpp"
#include "settings.hpp"

#include <chrono>
#include <fstream>
#include <set>
#include <Highs.h>

using namespace std;

namespace ilp_common
{

/*
 * ILP Assignment using HiGHS MIP solver.
 *
 * Variables:
 *   e[0..E-1]  : binary — trip-vehicle assignment (1 = assign trip i)
 *   x[0..K-1]  : binary — unserved indicator (1 = request k is unserved)
 *
 * Objective:
 *   min  sum_i  cost_i * e_i  +  MISS_COST * sum_k  x_k
 *
 * Constraint 1 (one trip per vehicle):
 *   For each vehicle v:  sum of e_i over trips of v  == 1   (ILP_FULL)
 *                    or  sum of e_i over trips of v  <= 1   (other modes)
 *
 * Constraint 2 (each request served or unserved):
 *   For each request r_k:
 *     sum of e_i (over trips containing r_k)  +  x_k  ==  1
 *     If r_k was previously assigned: sum of e_i == 1 (x_k forced to 0)
 */
map<Vehicle*,Trip> ilp_assignment(
        map<Vehicle*, vector<Trip>> const & trip_list,
        vector<Request*> const & requests,
        int time)
{
    int K = requests.size();
    int E = 0; // total number of trip decision variables

    // Count total trips and build cost vector
    vector<double> costs;
    map<int, set<int>> rids_to_trips;  // request id -> set of trip indices

    for (auto &id_trip_pair : trip_list)
    {
        vector<Trip> trips = id_trip_pair.second;
        for (auto &trip : trips)
        {
            costs.push_back(trip.cost);
            for (Request* request : trip.requests)
            {
                int id = request->id;
                rids_to_trips[id].insert(E);
            }
            E++;
        }
    }

    if (E == 0)
        return {};

    // Total variables: E trip vars + K unserved vars
    int numVars = E + K;
    int numCols = numVars;

    // ─── Build the HiGHS model ──────────────────────────────────────────
    Highs highs;
    highs.setOptionValue("output_flag", OPTIMIZER_VERBOSE);
    highs.setOptionValue("time_limit", 60.0);
    highs.setOptionValue("mip_rel_gap", 1e-8);

    HighsModel model;
    model.lp_.num_col_ = numCols;
    model.lp_.sense_ = ObjSense::kMinimize;

    // Column bounds: all binary [0, 1]
    model.lp_.col_lower_.assign(numCols, 0.0);
    model.lp_.col_upper_.assign(numCols, 1.0);

    // Objective coefficients
    model.lp_.col_cost_.resize(numCols);
    for (int i = 0; i < E; i++)
        model.lp_.col_cost_[i] = costs[i];
    for (int k = 0; k < K; k++)
    {
        if (ASSIGNMENT_OBJECTIVE == AO_RMT)
            model.lp_.col_cost_[E + k] = RMT_REWARD * requests[k]->ideal_traveltime;
        else
            model.lp_.col_cost_[E + k] = MISS_COST;
    }

    // Integrality: all binary
    model.lp_.integrality_.resize(numCols, HighsVarType::kInteger);

    // ─── Build constraint matrix in CSR format ──────────────────────────
    // Count constraints:
    //   - One per vehicle (constraint 1)
    //   - One per request (constraint 2)
    int numVehicles = trip_list.size();
    int numRows = numVehicles + K;
    model.lp_.num_row_ = numRows;

    // Row bounds
    model.lp_.row_lower_.resize(numRows);
    model.lp_.row_upper_.resize(numRows);

    // Build sparse matrix in triplet form, then convert to CSC
    vector<int> astart;    // column start
    vector<int> aindex;    // row indices
    vector<double> avalue; // values

    // We'll build in row-major (CSR) then let HiGHS handle it
    // Actually, HiGHS supports addRow, let's use the API directly.

    // First, pass the model columns
    highs.addCols(numCols,
                  model.lp_.col_cost_.data(),
                  model.lp_.col_lower_.data(),
                  model.lp_.col_upper_.data(),
                  0, nullptr, nullptr, nullptr);

    // Set integrality
    for (int i = 0; i < numCols; i++)
        highs.changeColIntegrality(i, HighsVarType::kInteger);

    // ─── Constraint 1: One trip per vehicle ─────────────────────────────
    {
        int count = 0;
        for (auto &id_trip_pair : trip_list)
        {
            int vid = id_trip_pair.first->id;
            int numTrips = id_trip_pair.second.size();

            vector<int> indices(numTrips);
            vector<double> values(numTrips, 1.0);
            for (int j = 0; j < numTrips; j++)
                indices[j] = count + j;

            if (ALGORITHM == ILP_FULL)
                highs.addRow(1.0, 1.0, numTrips, indices.data(), values.data()); // == 1
            else
                highs.addRow(-kHighsInf, 1.0, numTrips, indices.data(), values.data()); // <= 1

            count += numTrips;
        }
    }

    // ─── Constraint 2: Each request served or unserved ──────────────────
    for (int k = 0; k < K; k++)
    {
        int id = requests[k]->id;
        set<int> &trip_indices = rids_to_trips[id];

        if (requests[k]->assigned)
        {
            // Request was previously assigned: must remain assigned (x_k = 0)
            // sum(e_i for trips containing r_k) == 1
            vector<int> indices(trip_indices.begin(), trip_indices.end());
            vector<double> values(indices.size(), 1.0);
            highs.addRow(1.0, 1.0, indices.size(), indices.data(), values.data());
        }
        else
        {
            // sum(e_i for trips containing r_k) + x_k == 1
            vector<int> indices(trip_indices.begin(), trip_indices.end());
            indices.push_back(E + k); // x_k variable
            vector<double> values(indices.size(), 1.0);
            highs.addRow(1.0, 1.0, indices.size(), indices.data(), values.data());
        }
    }

    {
        int assigned_count = 0;
        for (auto r : requests)
            if (r->assigned)
                assigned_count++;
        cout << "Number of assigned requests: " << assigned_count << "/" << requests.size() << endl;
    }

    // ─── Solve ──────────────────────────────────────────────────────────
    auto solve_start = chrono::high_resolution_clock::now();
    highs.run();
    auto solve_end = chrono::high_resolution_clock::now();
    double solve_time = 0.000001 * chrono::duration_cast<chrono::microseconds>(solve_end - solve_start).count();

    // Extract solution
    const vector<double>& solution = highs.getSolution().col_value;

    vector<int> assignments(E);
    int icount = 0;
    for (int i = 0; i < E; i++)
    {
        assignments[i] = (solution[i] > 0.5) ? 1 : 0;
        icount += assignments[i];
    }
    cout << "Made " << icount << " assignments." << endl;

    // Write statistics
    {
        double obj_val = 0.0, mip_gap_val = 0.0;
        highs.getInfoValue("objective_function_value", obj_val);
        highs.getInfoValue("mip_gap", mip_gap_val);

        ofstream ilpfile(RESULTS_DIRECTORY + "/ilp.csv", std::ios_base::app);
        ilpfile << encode_time(time) << "\t";
        ilpfile << obj_val << "\t";
        ilpfile << solve_time << "\t";
        ilpfile << "N/A" << "\t"; // abs gap
        ilpfile << mip_gap_val << "\t";
        ilpfile << icount << "\t";
        bool is_optimal = (highs.getModelStatus() == HighsModelStatus::kOptimal);
        ilpfile << (is_optimal ? "Optimal" : "Suboptimal") << endl;
    }

    // Build result map
    map<Vehicle*, Trip> assigned_trips;
    int count = 0;
    for (auto & x : trip_list)
    {
        Vehicle* v = x.first;
        vector<Trip> const* trips = &x.second;
        for (int r = 0; r < (int)trips->size(); r++)
            if (assignments[r + count] > 0.5)
            {
                assigned_trips[v] = (*trips)[r];
                break;
            }

        count += trips->size();
    }

    return assigned_trips;
}

} // namespace ilp_common
