# ═══════════════════════════════════════════════════════════════════════════
# Experiment Runner — Semi-Centralized Ride-Sharing Experiments (E1–E6)
#
# This script runs the complete experiment matrix for the master thesis,
# comparing the proposed semi-centralized architecture against baselines
# and ablations across multiple fleet sizes and time windows.
#
# Usage:   powershell -ExecutionPolicy Bypass -File run_experiments.ps1
# ═══════════════════════════════════════════════════════════════════════════

$env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"

$PROG = ".\build\prog.exe"
$THREADS = 4
$RTV_TIMELIMIT = 1000  # ms per vehicle for RTV graph construction

# ─── Common parameters ──────────────────────────────────────────────────
$COMMON = @(
    "INTERVAL",        "60",
    "RTV_TIMELIMIT",   "$RTV_TIMELIMIT",
    "MAX_WAITING",     "300",
    "MAX_DETOUR",      "600"
)

# ─── Pipeline modes to test ────────────────────────────────────────────
$MODES = @(
    "CENTRALIZED",          # B1: Baseline (Alonso-Mora)
    "SEMI_CENTRALIZED",     # Proposed
    "GEO_GRID",             # B2: Geographic grid
    "GREEDY",               # B3: Greedy insertion
    "ABLATION_NO_ADAPTIVE", # A1: No adaptive epoch
    "ABLATION_NO_PHASE3",   # A2: No Phase 3
    "ABLATION_KMEANS"       # A3: K-means decomposition
)

# ─── Experiment matrix ─────────────────────────────────────────────────
# E1: Fleet size scalability    (varying VEHICLE_LIMIT)
# E2: Time window sensitivity   (30-min windows across the day)
# E3: Full comparison           (1-hour peak, all modes)

$FLEET_SIZES = @(50, 100, 200, 500, 1000)
$BASE_DIR = "experiments"

function Run-Experiment {
    param(
        [string]$Name,
        [string]$Mode,
        [int]$VehicleLimit,
        [int]$InitialTime,
        [int]$FinalTime,
        [string]$ExtraParams = ""
    )

    $results_dir = "$BASE_DIR\${Name}\${Mode}_V${VehicleLimit}"
    New-Item -ItemType Directory -Path $results_dir -Force | Out-Null

    $args_list = @($THREADS) + $COMMON + @(
        "VEHICLE_LIMIT",   "$VehicleLimit",
        "INITIAL_TIME",    "$InitialTime",
        "FINAL_TIME",      "$FinalTime",
        "PIPELINE_MODE",   "$Mode",
        "RESULTS_DIRECTORY", "$results_dir"
    )

    if ($ExtraParams -ne "") {
        $args_list += $ExtraParams -split " "
    }

    $timestamp = Get-Date -Format "HH:mm:ss"
    Write-Host "[$timestamp] Running: $Name | $Mode | V=$VehicleLimit | T=$InitialTime-$FinalTime" -ForegroundColor Cyan

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & $PROG $args_list 2>&1 | Out-File -FilePath "$results_dir\stdout.log" -Encoding UTF8
    $sw.Stop()

    $elapsed = $sw.Elapsed.TotalSeconds
    Write-Host "[$timestamp]   -> Completed in $([math]::Round($elapsed, 1))s" -ForegroundColor Green

    # Extract key metrics from results.log
    $results_file = "$results_dir\results.log"
    if (Test-Path $results_file) {
        $content = Get-Content $results_file -Raw
        $service_rate = [regex]::Match($content, "Service Rate\s+([\d.]+)").Groups[1].Value
        $avg_waiting  = [regex]::Match($content, "Avg Waiting\s+([\d.]+)").Groups[1].Value
        $avg_delay    = [regex]::Match($content, "Avg Delay\s+([\d.]+)").Groups[1].Value
        $shared_rate  = [regex]::Match($content, "Shared rate\s+([\d.]+)").Groups[1].Value

        Write-Host "[$timestamp]   Service=$service_rate% Waiting=$avg_waiting Delay=$avg_delay Shared=$shared_rate%" -ForegroundColor Yellow
    }

    return @{
        Name = $Name
        Mode = $Mode
        Vehicles = $VehicleLimit
        Time = "$InitialTime-$FinalTime"
        Elapsed = $elapsed
        ResultsDir = $results_dir
    }
}

# ═══════════════════════════════════════════════════════════════════════════
Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host "  SEMI-CENTRALIZED RIDE-SHARING — EXPERIMENT SUITE" -ForegroundColor Magenta
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host ""

$all_results = @()

# ─── E1: Quick validation (small scale) ────────────────────────────────
Write-Host "─── E1: Quick Validation (10 vehicles, 5-min window) ───" -ForegroundColor White
foreach ($mode in $MODES) {
    $result = Run-Experiment -Name "E1_validation" -Mode $mode `
        -VehicleLimit 10 -InitialTime 70000 -FinalTime 70500
    $all_results += $result
}

# ─── E2: Fleet size scalability ────────────────────────────────────────
Write-Host ""
Write-Host "─── E2: Fleet Size Scalability (30-min peak hour) ─────" -ForegroundColor White
foreach ($fleet in $FLEET_SIZES) {
    foreach ($mode in @("CENTRALIZED", "SEMI_CENTRALIZED")) {
        $result = Run-Experiment -Name "E2_scalability" -Mode $mode `
            -VehicleLimit $fleet -InitialTime 70000 -FinalTime 73000
        $all_results += $result
    }
}

# ─── E3: Full comparison (all modes, peak hour) ───────────────────────
Write-Host ""
Write-Host "─── E3: Full Comparison (200 vehicles, 30-min peak) ───" -ForegroundColor White
foreach ($mode in $MODES) {
    $result = Run-Experiment -Name "E3_comparison" -Mode $mode `
        -VehicleLimit 200 -InitialTime 70000 -FinalTime 73000
    $all_results += $result
}

# ─── E4: Ablation study (proposed vs ablations) ──────────────────────
Write-Host ""
Write-Host "─── E4: Ablation Study (200 vehicles, 30-min peak) ────" -ForegroundColor White
foreach ($mode in @("SEMI_CENTRALIZED", "ABLATION_NO_ADAPTIVE", "ABLATION_NO_PHASE3", "ABLATION_KMEANS")) {
    $result = Run-Experiment -Name "E4_ablation" -Mode $mode `
        -VehicleLimit 200 -InitialTime 70000 -FinalTime 73000
    $all_results += $result
}

# ─── Summary ──────────────────────────────────────────────────────────
Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host "  EXPERIMENT SUITE COMPLETE" -ForegroundColor Magenta
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host ""
Write-Host "Total experiments: $($all_results.Count)" -ForegroundColor Green
Write-Host "Results saved to: $BASE_DIR\" -ForegroundColor Green

# Save summary CSV
$summary_csv = "$BASE_DIR\summary.csv"
"Name,Mode,Vehicles,TimeWindow,ElapsedSeconds,ResultsDir" | Out-File $summary_csv -Encoding UTF8
foreach ($r in $all_results) {
    "$($r.Name),$($r.Mode),$($r.Vehicles),$($r.Time),$($r.Elapsed),$($r.ResultsDir)" |
        Out-File $summary_csv -Append -Encoding UTF8
}
Write-Host "Summary: $summary_csv" -ForegroundColor Green
