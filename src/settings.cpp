/*
 * The MIT License
 *
 * Copyright 2018 Matthew Zalesak.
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

#include "formatting.hpp" 
#include "settings.hpp"

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>

using namespace std;

// These are the default values if not set otherwise.
Algorithm ALGORITHM = ILP_FULL;
double alpha = 0.5;
AssignmentObjective ASSIGNMENT_OBJECTIVE = AO_SERVICERATE;
int CARSIZE = 4;
Ctsp CTSP = FIX_PREFIX;
CtspObjective CTSP_OBJECTIVE = CTSP_VMT;
string DATAROOT = "data";
int DWELL_ALIGHT = 0;
int DWELL_PICKUP = 0;
string EDGECOST_FILE = "edges.csv";
int FINAL_TIME = 240000;
int INITIAL_TIME = 0;       // Time in HHMMSS
int INTERVAL = 60;
bool LAST_MINUTE_SERVICE;
int MAX_DETOUR = 600;
int MAX_WAITING = 300;
string REQUEST_DATA_FILE = "requests.csv";
string RESULTS_DIRECTORY = "results";
int RTV_TIMELIMIT = 0;
string TIMEFILE = "times.csv";
string VEHICLE_DATA_FILE = "vehicles.csv";
int VEHICLE_LIMIT = 1000; // 0;
PipelineMode PIPELINE_MODE = CENTRALIZED;  // Default: use original Alonso-Mora centralized

// Semi-centralized / Decomposed mode settings
double SF_THRESHOLD = 150.0;
int CLUSTER_MAX = 20;
int CLUSTER_TARGET = 15;
double EPOCH_MIN = 10.0;
double EPOCH_MAX = 120.0;
double EMA_ALPHA = 0.5;
double TEMPORAL_WINDOW = 600.0;
bool USE_CLUSTER_REBALANCE = true;  // Default: use cluster-aware rebalancing for semi-centralized modes
int LOUVAIN_SEED = 42;  // Default seed for Louvain randomized node ordering

map<string,Algorithm> algorithm_index {
    {"ILP_FULL", ILP_FULL}};
map<string,Ctsp> ctsp_index {
    {"FULL", FULL},
    {"FIX_ONBOARD", FIX_ONBOARD},
    {"FIX_PREFIX", FIX_PREFIX},
    {"MEGA_TSP", MEGA_TSP}};
map<string,CtspObjective> ctspobjective_index {
    {"CTSP_VMT", CTSP_VMT},
    {"CTSP_TOTALDROPOFFTIME", CTSP_TOTALDROPOFFTIME},
    {"CTSP_TOTALWAITING", CTSP_TOTALWAITING}};
map<string,AssignmentObjective> assignmentobjective_index {
    {"AO_SERVICERATE", AO_SERVICERATE},
    {"AO_RMT", AO_RMT}};


string process_string(string & s)
{
    if (s.size() && s[s.size() - 1] == '/')
        s.pop_back();
    return s;
}

void initialize(int argc, char** argv)
{
    for (auto i = 2; i + 1 < argc; i += 2)  // Skip first two arguments, program name and num_threads.
    {
        string key(argv[i]);
        string value(argv[i + 1]);
    
        if (key == "DATAROOT")
            DATAROOT = process_string(value);
        else if (key == "RESULTS_DIRECTORY")
            RESULTS_DIRECTORY = process_string(value);
        else if (key == "TIMEFILE")
            TIMEFILE = process_string(value);
        else if (key == "EDGECOST_FILE")
            EDGECOST_FILE = process_string(value);
        else if (key == "VEHICLE_LIMIT")
            VEHICLE_LIMIT = stoi(value);
        else if (key == "MAX_WAITING")
            MAX_WAITING = stoi(value);
        else if (key == "MAX_DETOUR")
            MAX_DETOUR = stoi(value);
        else if (key == "REQUEST_DATA_FILE")
            REQUEST_DATA_FILE = process_string(value);
        else if (key == "VEHICLE_DATA_FILE")
            VEHICLE_DATA_FILE = process_string(value);
        else if (key == "CARSIZE")
            CARSIZE = stoi(value);
        else if (key == "INITIAL_TIME")
            INITIAL_TIME = stoi(value);
        else if (key == "FINAL_TIME")
            FINAL_TIME = stoi(value);
        else if (key == "ALGORITHM")
            if (algorithm_index.count(value))
                ALGORITHM = algorithm_index[value];
            else
                throw runtime_error("Could not find algorithm index in settings.cpp: " + value);
        else if (key == "CTSP")
            if (ctsp_index.count(value))
                CTSP = ctsp_index[value];
            else
                throw runtime_error("Could not find CTSP index in settings.cpp: " + value);
        else if (key == "CTSP_OBJECTIVE")
            if (ctspobjective_index.count(value))
                CTSP_OBJECTIVE = ctspobjective_index[value];
            else
                throw runtime_error("Could not find CTSP OBJECTIVE index in settings.cpp: " + value);
        else if (key == "ALPHA")
           alpha = stod(value);
        else if (key == "ASSIGNMENT_OBJECTIVE")
            if (assignmentobjective_index.count(value))
                ASSIGNMENT_OBJECTIVE = assignmentobjective_index[value];
            else
                throw runtime_error("Could not find Assignment Objective in index in settings.cpp: " + value);
        else if (key == "LAST_MINUTE_SERVICE")
        {
            string s = value;
            transform(s.begin(), s.end(), s.begin(),
                      [](unsigned char c) { return tolower(c); });
            if (s == "true")
                LAST_MINUTE_SERVICE = true;
            else if (s == "false")
                LAST_MINUTE_SERVICE = false;
            else
            {
                cout << "For " << key << " trying to interpret \"" << value << "\"." << endl;
                throw runtime_error("Argument could not be converted into a boolean.");
            }
        }
        else if (key == "INTERVAL")
            INTERVAL = stoi(value);
        else if (key == "RTV_TIMELIMIT")
            RTV_TIMELIMIT = stoi(value);
        else if (key == "DWELL_PICKUP")
            DWELL_PICKUP = stoi(value);
        else if (key == "DWELL_ALIGHT")
            DWELL_ALIGHT = stoi(value);
        else if (key == "PIPELINE_MODE")
        {
            if (value == "CENTRALIZED")
                PIPELINE_MODE = CENTRALIZED;
            else if (value == "SEMI_CENTRALIZED")
                PIPELINE_MODE = SEMI_CENTRALIZED;
            else if (value == "BASELINE_CTA")
                PIPELINE_MODE = BASELINE_CTA;
            else if (value == "GEO_GRID")
                PIPELINE_MODE = GEO_GRID;
            else if (value == "GREEDY")
                PIPELINE_MODE = GREEDY;
            else if (value == "ABLATION_NO_ADAPTIVE")
                PIPELINE_MODE = ABLATION_NO_ADAPTIVE;
            else if (value == "ABLATION_NO_PHASE3")
                PIPELINE_MODE = ABLATION_NO_PHASE3;
            else if (value == "ABLATION_KMEANS")
                PIPELINE_MODE = ABLATION_KMEANS;
            else
                throw runtime_error("Unknown PIPELINE_MODE: " + value);
        }
        else if (key == "SF_THRESHOLD")
            SF_THRESHOLD = stod(value);
        else if (key == "CLUSTER_MAX")
            CLUSTER_MAX = stoi(value);
        else if (key == "CLUSTER_TARGET")
            CLUSTER_TARGET = stoi(value);
        else if (key == "EPOCH_MIN")
            EPOCH_MIN = stod(value);
        else if (key == "EPOCH_MAX")
            EPOCH_MAX = stod(value);
        else if (key == "EMA_ALPHA")
            EMA_ALPHA = stod(value);
        else if (key == "TEMPORAL_WINDOW")
            TEMPORAL_WINDOW = stod(value);
        else if (key == "USE_CLUSTER_REBALANCE")
        {
            string s = value;
            transform(s.begin(), s.end(), s.begin(),
                      [](unsigned char c) { return tolower(c); });
            USE_CLUSTER_REBALANCE = (s == "true" || s == "1");
        }
        else if (key == "LOUVAIN_SEED")
            LOUVAIN_SEED = stoi(value);
        else
            throw runtime_error("Argument not recognized: " + key);
    }
}
