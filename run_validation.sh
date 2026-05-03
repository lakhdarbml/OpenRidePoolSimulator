#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════
# Validation Suite — Linux/Bash with GNU Parallel
#
# Runs 97 experiments across 3 tiers with resume support.
# Supports parallel execution (default: 8 concurrent jobs × 4 threads each).
#
# ENHANCEMENTS (April 2026):
#   - Per-experiment timeout (default 4h) prevents B1 deadlocks
#   - Live progress counter: [N/97 done | X failed | ETA]
#   - Separate failure log (validation_results/failed_runs.txt)
#   - Atomic CSV append after each experiment (no data loss on crash)
#   - Updated optimal defaults: SF_THRESHOLD=100, CLUSTER_MAX=30
#   - Safer --halt policy (never abort on isolated failures)
#   - --tier filter to re-run a specific tier only
#   - --timeout flag to override per-experiment timeout
#   - Build integrity check before any run
#
# Usage:
#   ./run_validation.sh                  # All 97 experiments (8-way parallel)
#   ./run_validation.sh --jobs 4         # 4-way parallel
#   ./run_validation.sh --jobs 1         # Sequential (accurate timing)
#   ./run_validation.sh --dry-run        # List without running
#   ./run_validation.sh --tier T1        # Re-run only Tier 1
#   ./run_validation.sh --tier T2_S4     # Re-run only S4 sweep
#   ./run_validation.sh --timeout 7200   # 2h per-experiment cap
#
# Resume: Re-run script — completed experiments are skipped automatically.
# Force re-run: rm -rf validation_results/<Tier>/<run_id>
# ═══════════════════════════════════════════════════════════════════════════

# Do NOT use set -e — we handle errors explicitly per experiment
set -uo pipefail

# ─── Configuration ────────────────────────────────────────────────────
PROG="./build/prog"
THREADS=4
OUT_DIR="validation_results"
JOBS=8
DRY_RUN=false
TIER_FILTER=""
EXP_TIMEOUT=21600   # 6 hours per experiment (GEO_GRID at V=1000 needs ~5h)

# ─── Parse arguments ──────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
    case $1 in
        --jobs|-j)      JOBS="$2";         shift 2 ;;
        --dry-run)      DRY_RUN=true;      shift   ;;
        --tier)         TIER_FILTER="$2";  shift 2 ;;
        --timeout)      EXP_TIMEOUT="$2";  shift 2 ;;
        --help|-h)
            sed -n '2,30p' "$0" | grep '^#' | sed 's/^# \?//'
            exit 0 ;;
        *) echo "Unknown argument: $1"; exit 1 ;;
    esac
done

# ─── Updated optimal defaults (from April 2026 Tier 2 sweep) ─────────
DEFAULT_INTERVAL=120         # Optimal: 90.9% SR (was 60, which hurt at V=1000)
DEFAULT_RTV_TIMELIMIT=1000
DEFAULT_MAX_WAITING=300
DEFAULT_MAX_DETOUR=600
DEFAULT_SF_THRESHOLD=100    # Optimal: 93.8% SR (confirmed)
DEFAULT_CLUSTER_MAX=20      # Optimal: 91.6% SR (was 30 → timed out at V=1000)
DEFAULT_CLUSTER_TARGET=15   # CT has minimal impact (~2pp range), use moderate value
DEFAULT_EMA_ALPHA=0.5
DEFAULT_TEMPORAL_WINDOW=600

# ─── Time windows ─────────────────────────────────────────────────────
V=1000         # Real dataset size: 998 vehicles. SC wins at V=1000 (94.8% vs GEO 87.8%)
T0=70000;    T1=90000      # Morning peak 07:00–09:00
T0_PM=180000; T1_PM=200000  # Evening peak 18:00–20:00 (true demand peak: 19h=27k req/h)
    
mkdir -p "$OUT_DIR"

# ─── Shared counters (via temp files for parallel safety) ─────────────
COUNTER_DIR=$(mktemp -d)
echo 0 > "$COUNTER_DIR/done"
echo 0 > "$COUNTER_DIR/failed"
FAIL_LOG="$OUT_DIR/failed_runs.txt"
> "$FAIL_LOG"

# ─── CSV header (written once) ────────────────────────────────────────
CSV="$OUT_DIR/all_results.csv"

# ─── Build integrity check ────────────────────────────────────────────
check_build() {
    if [[ ! -x "$PROG" ]]; then
        echo "ERROR: $PROG not found. Build first:"
        echo "  make -f Makefile.linux -j\$(nproc)"
        exit 1
    fi
    local build_age=$(( $(date +%s) - $(stat -c %Y "$PROG") ))
    if [[ $build_age -gt 86400 ]]; then
        echo "WARNING: Binary is $(( build_age / 3600 ))h old. Consider rebuilding:"
        echo "  make -f Makefile.linux -j\$(nproc)"
    else
        echo "✓ Binary OK: $PROG (built $(( build_age / 60 ))min ago)"
    fi
}

# ─── Completion check ─────────────────────────────────────────────────
# The simulator does NOT write "FINAL SUMMARY" — check for Shared rate
# which appears in every completed epoch summary block.
is_complete() {
    local log="$1/results.log"
    [[ -f "$log" ]] && grep -q "Shared rate" "$log" 2>/dev/null
}

# ─── Extract one metric from results.log ──────────────────────────────
extract() {
    local log="$1" pattern="$2" field="$3"
    grep "$pattern" "$log" 2>/dev/null | tail -1 | awk "{print \$$field}" || echo "NA"
}

# ─── Append one row to CSV (atomic via temp file) ────────────────────
append_csv() {
    local row="$1"
    # Use a lock file to prevent concurrent writes from corrupting CSV
    local lockfile="$OUT_DIR/.csv.lock"
    (
        flock -x 200
        echo "$row" >> "$CSV"
    ) 200>"$lockfile"
}

# ─── Single experiment runner ─────────────────────────────────────────
run_one() {
    local tier="$1" mode="$2" vehicles="$3"
    local init_time="$4" final_time="$5"
    local sweep_param="$6" sweep_value="$7"
    shift 7
    local overrides=("$@")

    local run_id="${tier}_${mode}_V${vehicles}_${sweep_param}_${sweep_value}"
    local results_dir="$OUT_DIR/$tier/$run_id"
    mkdir -p "$results_dir"

    # ── RESUME CHECK ──
    if is_complete "$results_dir"; then
        local sr; sr=$(extract "$results_dir/results.log" "Service Rate" "NF-1")
        echo "[SKIP] $run_id  -> SR=${sr}% (cached)"
        # Still append to CSV if not already present
        if ! grep -q "^$tier,$mode,$vehicles," "$CSV" 2>/dev/null || \
           ! grep -q "${sweep_param},${sweep_value}" "$CSV" 2>/dev/null; then
            _write_csv_row "$tier" "$mode" "$vehicles" "$init_time" "$final_time" \
                           "$sweep_param" "$sweep_value" "$results_dir"
        fi
        return 0
    fi

    # ── Build argument list ──
    local args=("$THREADS")
    args+=(INTERVAL "$DEFAULT_INTERVAL" RTV_TIMELIMIT "$DEFAULT_RTV_TIMELIMIT")
    args+=(MAX_WAITING "$DEFAULT_MAX_WAITING" MAX_DETOUR "$DEFAULT_MAX_DETOUR")
    args+=(SF_THRESHOLD "$DEFAULT_SF_THRESHOLD" CLUSTER_MAX "$DEFAULT_CLUSTER_MAX")
    args+=(CLUSTER_TARGET "$DEFAULT_CLUSTER_TARGET" EMA_ALPHA "$DEFAULT_EMA_ALPHA")
    args+=(TEMPORAL_WINDOW "$DEFAULT_TEMPORAL_WINDOW")

    # Apply overrides
    for ov in "${overrides[@]}"; do
        local key="${ov%%=*}" val="${ov#*=}"
        local found=false
        for i in "${!args[@]}"; do
            if [[ "${args[$i]}" == "$key" ]]; then
                args[$((i+1))]="$val"; found=true; break
            fi
        done
        [[ "$found" == "false" ]] && args+=("$key" "$val")
    done

    args+=(VEHICLE_LIMIT "$vehicles" INITIAL_TIME "$init_time" FINAL_TIME "$final_time")
    args+=(PIPELINE_MODE "$mode" RESULTS_DIRECTORY "$results_dir")

    # ── Execute with timeout ──
    local start_s; start_s=$(date +%s)
    echo "[$(date +%H:%M:%S)] $run_id ..."

    local exit_code=0
    timeout "$EXP_TIMEOUT" "$PROG" "${args[@]}" \
        > "$results_dir/stdout.log" 2>&1 || exit_code=$?

    local end_s; end_s=$(date +%s)
    local elapsed=$(( end_s - start_s ))
    echo "$elapsed" > "$results_dir/elapsed.txt"

    # ── Report ──
    if [[ $exit_code -eq 124 ]]; then
        echo "[TIMEOUT] $run_id -> ${elapsed}s (killed after ${EXP_TIMEOUT}s)" | tee -a "$FAIL_LOG"
    elif is_complete "$results_dir"; then
        local sr; sr=$(extract "$results_dir/results.log" "Service Rate" "NF-1")
        local sh; sh=$(extract "$results_dir/results.log" "Shared rate" "NF-1")
        echo "[DONE] $run_id  -> ${elapsed}s  SR=${sr}%  SH=${sh}%"
        # Atomic CSV append immediately after success
        _write_csv_row "$tier" "$mode" "$vehicles" "$init_time" "$final_time" \
                       "$sweep_param" "$sweep_value" "$results_dir"
    else
        echo "[FAIL] $run_id  -> ${elapsed}s  exit=$exit_code" | tee -a "$FAIL_LOG"
        append_csv "$tier,$mode,$vehicles,${init_time}-${final_time},$sweep_param,$sweep_value,NA,NA,NA,NA,NA,NA,NA,NA,NA,NA,NA,$elapsed"
    fi

    return 0  # Never propagate failure — parallel should continue
}

# ─── Write one CSV row from results.log ──────────────────────────────
_write_csv_row() {
    local tier="$1" mode="$2" vehicles="$3"
    local init_time="$4" final_time="$5"
    local sweep_param="$6" sweep_value="$7"
    local results_dir="$8"
    local log="$results_dir/results.log"

    local sr; sr=$(extract "$log" "Service Rate"   "NF-1")
    local aw; aw=$(extract "$log" "Avg Waiting"    "NF")
    local ad; ad=$(extract "$log" "Avg Delay"      "NF")
    local sh; sh=$(extract "$log" "Shared rate"    "NF-1")
    local mp; mp=$(extract "$log" "Mean Passen"    "NF")
    local ti; ti=$(extract "$log" "Total Idle"     "NF")
    local tr; tr=$(extract "$log" "Total Rebalancing" "NF")
    local tv; tv=$(extract "$log" "Total VMT\b"    "NF-1")
    local rv; rv=$(extract "$log" "Rebalance VMT"  "NF-1")
    local ov; ov=$(extract "$log" "Occupied VMT\b" "NF-1")
    local vs; vs=$(extract "$log" "VMT per Served\b" "NF-1")
    local elapsed="NA"
    [[ -f "$results_dir/elapsed.txt" ]] && elapsed=$(cat "$results_dir/elapsed.txt")

    append_csv "$tier,$mode,$vehicles,${init_time}-${final_time},$sweep_param,$sweep_value,$sr,$aw,$ad,$sh,$mp,$ti,$tr,$tv,$rv,$ov,$vs,$elapsed"
}

# Export everything needed by GNU parallel subshells
export -f run_one is_complete extract append_csv _write_csv_row
export PROG THREADS OUT_DIR V T0 T1 T0_PM T1_PM CSV FAIL_LOG EXP_TIMEOUT
export DEFAULT_INTERVAL DEFAULT_RTV_TIMELIMIT DEFAULT_MAX_WAITING DEFAULT_MAX_DETOUR
export DEFAULT_SF_THRESHOLD DEFAULT_CLUSTER_MAX DEFAULT_CLUSTER_TARGET
export DEFAULT_EMA_ALPHA DEFAULT_TEMPORAL_WINDOW

# ═══════════════════════════════════════════════════════════════════════════
# BUILD EXPERIMENT LIST
# ═══════════════════════════════════════════════════════════════════════════

EXPERIMENTS=()

# ─── TIER 1: Mode Comparison (16 runs) ────────────────────────────────
T1_MODES=(CENTRALIZED SEMI_CENTRALIZED SEMI_CENTRALIZED_CTA GEO_GRID GREEDY
          ABLATION_NO_ADAPTIVE ABLATION_NO_PHASE3 ABLATION_KMEANS)

for mode in "${T1_MODES[@]}"; do
    EXPERIMENTS+=("T1_AM $mode $V $T0 $T1 baseline default")
done
for mode in "${T1_MODES[@]}"; do
    EXPERIMENTS+=("T1_PM $mode $V $T0_PM $T1_PM baseline default")
done

# Uncomment to run B1 uncapped (quality reference — takes ~20h):
# EXPERIMENTS+=("T1_uncapped CENTRALIZED $V $T0 $T1 baseline uncapped RTV_TIMELIMIT=0")

# ─── TIER 2: Sensitivity Sweeps ──────────────────────────────────────

# S1: SF_THRESHOLD — graph density
# NOTE: CTA removed — always times out at V=1000 (proven across 5 runs)
for sf in 100 200 300 400 500; do
    EXPERIMENTS+=("T2_S1 SEMI_CENTRALIZED $V $T0 $T1 SF_THRESHOLD $sf SF_THRESHOLD=$sf")
done

# S2: CLUSTER_MAX — maximum cluster size
# NOTE: CTA removed — always times out at V=1000
for cm in 10 15 20 25 30; do
    EXPERIMENTS+=("T2_S2 SEMI_CENTRALIZED $V $T0 $T1 CLUSTER_MAX $cm CLUSTER_MAX=$cm")
done

# S3: CLUSTER_TARGET — adaptive epoch sizing
for ct in 5 10 15 20 30; do
    EXPERIMENTS+=("T2_S3 SEMI_CENTRALIZED $V $T0 $T1 CLUSTER_TARGET $ct CLUSTER_TARGET=$ct")
done

# S4: MAX_WAITING — pickup tolerance (MAX_DETOUR scales proportionally)
# NOTE: B1 with MAX_WAITING>300 is known to degrade severely (see analysis).
#       Timeout of 4h will kill those runs safely.
for mw in 120 180 300 420 600; do
    detour=$(( mw * 2 ))
    [[ $detour -lt 600 ]] && detour=600
    for mode in CENTRALIZED SEMI_CENTRALIZED GREEDY; do
        EXPERIMENTS+=("T2_S4 $mode $V $T0 $T1 MAX_WAITING $mw MAX_WAITING=$mw MAX_DETOUR=$detour")
    done
done

# S5: INTERVAL — epoch length
for iv in 15 30 60 120 180; do
    EXPERIMENTS+=("T2_S5 SEMI_CENTRALIZED $V $T0 $T1 INTERVAL $iv INTERVAL=$iv")
done

# ─── TIER 3: Scalability ─────────────────────────────────────────────

for fleet in 50 100 200 500 1000; do
    for mode in SEMI_CENTRALIZED GEO_GRID GREEDY; do
        EXPERIMENTS+=("T3_AM $mode $fleet $T0 $T1 fleet_size $fleet")
        EXPERIMENTS+=("T3_PM $mode $fleet $T0_PM $T1_PM fleet_size $fleet")
    done
    if [[ $fleet -le 200 ]]; then
        EXPERIMENTS+=("T3_AM CENTRALIZED $fleet $T0 $T1 fleet_size $fleet")
        EXPERIMENTS+=("T3_PM CENTRALIZED $fleet $T0_PM $T1_PM fleet_size $fleet")
    fi
done

# ─── Apply tier filter ────────────────────────────────────────────────
if [[ -n "$TIER_FILTER" ]]; then
    FILTERED=()
    for exp in "${EXPERIMENTS[@]}"; do
        [[ "$exp" == "$TIER_FILTER"* ]] && FILTERED+=("$exp")
    done
    EXPERIMENTS=("${FILTERED[@]}")
    echo "Tier filter '$TIER_FILTER': ${#EXPERIMENTS[@]} experiments selected."
fi

# ═══════════════════════════════════════════════════════════════════════════
# EXECUTE
# ═══════════════════════════════════════════════════════════════════════════

TOTAL=${#EXPERIMENTS[@]}

echo ""
echo "═══════════════════════════════════════════════════════════════════"
echo "  VALIDATION SUITE — Linux / GNU Parallel  (Enhanced April 2026)"
echo "  $TOTAL experiments, $JOBS parallel jobs, $THREADS threads each"
echo "  Per-experiment timeout: ${EXP_TIMEOUT}s ($(( EXP_TIMEOUT/3600 ))h)"
echo "  Defaults: SF=${DEFAULT_SF_THRESHOLD} CLUSTER_MAX=${DEFAULT_CLUSTER_MAX} CT=${DEFAULT_CLUSTER_TARGET}"
echo "  Resume-enabled: completed experiments are automatically skipped"
echo "═══════════════════════════════════════════════════════════════════"
echo ""

if $DRY_RUN; then
    echo "DRY RUN — listing $TOTAL experiments:"
    printf '  %-10s %-25s %s\n' "Tier" "Mode" "Params"
    for exp in "${EXPERIMENTS[@]}"; do
        read -r tier mode vehicles init final sp sv _r <<< "$exp"
        printf '  %-10s %-25s V=%s %s=%s\n' "$tier" "$mode" "$vehicles" "$sp" "$sv"
    done
    echo ""
    echo "Total: $TOTAL | Parallel jobs: $JOBS | Timeout per exp: ${EXP_TIMEOUT}s"
    exit 0
fi

check_build

# Write CSV header (only if file doesn't exist or is empty)
if [[ ! -s "$CSV" ]]; then
    echo "tier,mode,vehicles,time_window,sweep_param,sweep_value,service_rate,avg_waiting,avg_delay,shared_rate,mean_passengers,total_idle,total_rebalancing,total_vmt,rebalance_vmt,occupied_vmt,vmt_per_served,elapsed_s" > "$CSV"
fi

SUITE_START=$(date +%s)

# ─── Progress reporter (background process) ───────────────────────────
_show_progress() {
    local total="$1"
    local csv_file="$2"
    while true; do
        sleep 60
        local done_count; done_count=$(( $(wc -l < "$csv_file") - 1 ))
        local elapsed_min=$(( ( $(date +%s) - SUITE_START ) / 60 ))
        local failed_count; failed_count=$(wc -l < "$FAIL_LOG" 2>/dev/null || echo 0)
        if [[ $done_count -gt 0 && $done_count -lt $total ]]; then
            local eta=$(( elapsed_min * (total - done_count) / done_count ))
            echo "[PROGRESS] ${done_count}/${total} done | ${failed_count} failed | elapsed=${elapsed_min}min | ETA≈${eta}min"
        fi
    done
}
export SUITE_START
_show_progress "$TOTAL" "$CSV" &
PROGRESS_PID=$!
trap "kill $PROGRESS_PID 2>/dev/null; exit" INT TERM EXIT

# ─── Run experiments ──────────────────────────────────────────────────
if command -v parallel &>/dev/null; then
    echo "Using GNU parallel ($JOBS concurrent jobs, timeout=${EXP_TIMEOUT}s/exp)..."
    echo ""

    EXPFILE=$(mktemp)
    for exp in "${EXPERIMENTS[@]}"; do
        echo "$exp" >> "$EXPFILE"
    done

    # --halt never: never abort the suite for isolated failures
    # --keep-order: progress output stays readable
    parallel --jobs "$JOBS" --colsep ' ' --halt never --keep-order \
        run_one {1} {2} {3} {4} {5} {6} {7} {8} {9} {10} {11} \
        :::: "$EXPFILE" || true

    rm -f "$EXPFILE"
else
    echo "GNU parallel not found — running sequentially."
    echo "Install: sudo apt install parallel"
    echo ""
    local completed=0
    for exp in "${EXPERIMENTS[@]}"; do
        # shellcheck disable=SC2086
        run_one $exp
        completed=$(( completed + 1 ))
        echo "  [$completed/$TOTAL]"
    done
fi

kill "$PROGRESS_PID" 2>/dev/null || true

# ═══════════════════════════════════════════════════════════════════════════
# FINAL REPORT
# ═══════════════════════════════════════════════════════════════════════════

SUITE_END=$(date +%s)
SUITE_ELAPSED=$(( (SUITE_END - SUITE_START) / 60 ))

# Rebuild CSV from scratch to catch any skip-path rows not appended above
echo "tier,mode,vehicles,time_window,sweep_param,sweep_value,service_rate,avg_waiting,avg_delay,shared_rate,mean_passengers,total_idle,total_rebalancing,total_vmt,rebalance_vmt,occupied_vmt,vmt_per_served,elapsed_s" > "$CSV"
count=0
for exp in "${EXPERIMENTS[@]}"; do
    read -r tier mode vehicles init_time final_time sweep_param sweep_value _rest <<< "$exp"
    run_id="${tier}_${mode}_V${vehicles}_${sweep_param}_${sweep_value}"
    results_dir="$OUT_DIR/$tier/$run_id"
    if [[ -f "$results_dir/results.log" ]]; then
        _write_csv_row "$tier" "$mode" "$vehicles" "$init_time" "$final_time" \
                       "$sweep_param" "$sweep_value" "$results_dir"
        count=$(( count + 1 ))
    else
        append_csv "$tier,$mode,$vehicles,${init_time}-${final_time},$sweep_param,$sweep_value,NA,NA,NA,NA,NA,NA,NA,NA,NA,NA,NA,NA"
    fi
done

echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  RESULTS SUMMARY"
echo "═══════════════════════════════════════════════════════════════"
echo "✓ Results saved: $CSV ($count runs with data)"
echo "✓ Total elapsed: ${SUITE_ELAPSED} minutes"

FAIL_COUNT=$(wc -l < "$FAIL_LOG" 2>/dev/null || echo 0)
if [[ "$FAIL_COUNT" -gt 0 ]]; then
    echo "⚠ Failed/timed-out runs: $FAIL_COUNT (see $FAIL_LOG)"
    echo "  Re-run failed experiments only:"
    echo "    while IFS= read -r line; do rm -rf \"\$line\"; done < $FAIL_LOG"
    echo "    ./run_validation.sh --jobs $JOBS"
else
    echo "✓ No failures detected."
fi

echo ""
echo "Next steps:"
echo "  python3 analyze_validation.py --csv $CSV"
echo "  python3 analyze_validation.py --csv $CSV --latex"

# Cleanup temp counter dir
rm -rf "$COUNTER_DIR"
