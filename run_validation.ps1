# ═══════════════════════════════════════════════════════════════════════════
# Validation Suite — Systematic Parameter Tuning & Configuration Evaluation
#
# Tier 1: Full mode comparison (8 modes, default params)
# Tier 2: Parameter sensitivity sweeps (5 params × 5 values)
# Tier 3: Optimal configuration scalability (5 fleet sizes)
#
# Usage:   powershell -ExecutionPolicy Bypass -File run_validation.ps1
# ═══════════════════════════════════════════════════════════════════════════

$env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"

$PROG = ".\build\prog.exe"
$THREADS = 4
$OUT_DIR = "validation_results"
$PROGRESS_FILE = "$OUT_DIR\.progress.txt"

# ─── Create output directory ──────────────────────────────────────────
New-Item -ItemType Directory -Path $OUT_DIR -Force | Out-Null

# ─── Resume tracking ─────────────────────────────────────────────────
$script:run_count = 0
$script:skip_count = 0
$script:total_runs = 98
$script:suite_start = [System.Diagnostics.Stopwatch]::StartNew()

function Is-RunComplete {
    param([string]$ResultsDir)
    $file = "$ResultsDir\results.log"
    if (-not (Test-Path $file)) { return $false }
    $content = Get-Content $file -Raw -ErrorAction SilentlyContinue
    if ($null -eq $content) { return $false }
    return $content.Contains("FINAL SUMMARY")
}

function Write-Progress-Status {
    $done = $script:run_count + $script:skip_count
    $pct = [math]::Round(100 * $done / $script:total_runs, 1)
    $elapsed = $script:suite_start.Elapsed.TotalMinutes
    $rate = if ($script:run_count -gt 0) { $elapsed / $script:run_count } else { 0 }
    $remaining = [math]::Round($rate * ($script:total_runs - $done), 0)
    Write-Host "  [$done/$($script:total_runs) = ${pct}% | ${script:skip_count} skipped | ~${remaining}m left]" -ForegroundColor DarkGray
    Set-Content -Path $script:PROGRESS_FILE -Value "$done/$($script:total_runs) completed ($($script:skip_count) skipped)"
}

# ─── Default parameters ──────────────────────────────────────────────
$DEFAULTS = @{
    INTERVAL        = 60
    RTV_TIMELIMIT   = 1000
    MAX_WAITING     = 300
    MAX_DETOUR      = 600
    SF_THRESHOLD    = 300
    CLUSTER_MAX     = 20
    CLUSTER_TARGET  = 15
    EMA_ALPHA       = 0.5
    TEMPORAL_WINDOW = 600
}

# ─── Metric extraction helper ────────────────────────────────────────
function Extract-Metrics {
    param([string]$ResultsDir)

    $file = "$ResultsDir\results.log"
    if (-not (Test-Path $file)) { return $null }

    $content = Get-Content $file -Raw

    # Extract from FINAL SUMMARY block (last occurrence of each metric)
    $lines = Get-Content $file
    $in_final = $false
    $final_block = @{}
    foreach ($line in $lines) {
        if ($line -match "FINAL SUMMARY") { $in_final = $true; continue }
        if ($in_final -and $line -match "^\s+(\S.*?)\s+([\d.\-]+)") {
            $key = $Matches[1].Trim()
            $val = $Matches[2].Trim()
            $final_block[$key] = $val
        }
    }

    # Also extract last occurrence of per-epoch metrics
    $all_sr = [regex]::Matches($content, "Service Rate\s+([\d.]+)")
    $all_aw = [regex]::Matches($content, "Avg Waiting\s+([\d.]+)")
    $all_ad = [regex]::Matches($content, "Avg Delay\s+([\d.\-]+)")
    $all_sh = [regex]::Matches($content, "Shared rate\s+([\d.]+)")
    $all_mp = [regex]::Matches($content, "Mean Passen\s+([\d.]+)")

    $service_rate = if ($final_block.ContainsKey("Service Rate")) { $final_block["Service Rate"] }
                    elseif ($all_sr.Count -gt 0) { $all_sr[$all_sr.Count-1].Groups[1].Value }
                    else { "NA" }

    $avg_waiting = if ($all_aw.Count -gt 0) { $all_aw[$all_aw.Count-1].Groups[1].Value } else { "NA" }
    $avg_delay   = if ($all_ad.Count -gt 0) { $all_ad[$all_ad.Count-1].Groups[1].Value } else { "NA" }
    $shared_rate = if ($all_sh.Count -gt 0) { $all_sh[$all_sh.Count-1].Groups[1].Value } else { "NA" }
    $mean_pax    = if ($all_mp.Count -gt 0) { $all_mp[$all_mp.Count-1].Groups[1].Value } else { "NA" }

    $total_idle  = if ($final_block.ContainsKey("Total Idle")) { $final_block["Total Idle"] } else { "NA" }
    $total_rebal = if ($final_block.ContainsKey("Total Rebalancing")) { $final_block["Total Rebalancing"] } else { "NA" }
    $total_vmt   = if ($final_block.ContainsKey("Total VMT")) { $final_block["Total VMT"] } else { "NA" }
    $rebal_vmt   = if ($final_block.ContainsKey("Rebalance VMT")) { $final_block["Rebalance VMT"] } else { "NA" }
    $occ_vmt     = if ($final_block.ContainsKey("Occupied VMT")) { $final_block["Occupied VMT"] } else { "NA" }
    $vmt_served  = if ($final_block.ContainsKey("VMT per Served")) { $final_block["VMT per Served"] } else { "NA" }

    return @{
        ServiceRate      = $service_rate
        AvgWaiting       = $avg_waiting
        AvgDelay         = $avg_delay
        SharedRate       = $shared_rate
        MeanPassengers   = $mean_pax
        TotalIdle        = $total_idle
        TotalRebalancing = $total_rebal
        TotalVMT         = $total_vmt
        RebalanceVMT     = $rebal_vmt
        OccupiedVMT      = $occ_vmt
        VMTperServed     = $vmt_served
    }
}

# ─── Core run function (with resume support) ────────────────────────
function Run-Validation {
    param(
        [string]$Tier,
        [string]$Mode,
        [int]$Vehicles,
        [int]$InitTime,
        [int]$FinalTime,
        [string]$SweepParam = "baseline",
        [string]$SweepValue = "default",
        [hashtable]$Overrides = @{}
    )

    $run_id = "${Tier}_${Mode}_V${Vehicles}_${SweepParam}_${SweepValue}"
    $results_dir = "$OUT_DIR\$Tier\$run_id"
    New-Item -ItemType Directory -Path $results_dir -Force | Out-Null

    # ── RESUME CHECK: skip if already completed ──
    if (Is-RunComplete -ResultsDir $results_dir) {
        $metrics = Extract-Metrics -ResultsDir $results_dir
        $script:skip_count++
        Write-Host "[SKIP] $run_id" -ForegroundColor DarkYellow -NoNewline
        if ($null -ne $metrics) {
            Write-Host "  -> SR=$($metrics.ServiceRate)%  (cached)" -ForegroundColor DarkGray
        } else {
            Write-Host "  -> metrics unavailable" -ForegroundColor DarkGray
        }
        Write-Progress-Status
        return [PSCustomObject]@{
            tier              = $Tier
            mode              = $Mode
            vehicles          = $Vehicles
            time_window       = "${InitTime}-${FinalTime}"
            sweep_param       = $SweepParam
            sweep_value       = $SweepValue
            service_rate      = if ($metrics) { $metrics.ServiceRate } else { "NA" }
            avg_waiting       = if ($metrics) { $metrics.AvgWaiting } else { "NA" }
            avg_delay         = if ($metrics) { $metrics.AvgDelay } else { "NA" }
            shared_rate       = if ($metrics) { $metrics.SharedRate } else { "NA" }
            mean_passengers   = if ($metrics) { $metrics.MeanPassengers } else { "NA" }
            total_idle        = if ($metrics) { $metrics.TotalIdle } else { "NA" }
            total_rebalancing = if ($metrics) { $metrics.TotalRebalancing } else { "NA" }
            total_vmt         = if ($metrics) { $metrics.TotalVMT } else { "NA" }
            rebalance_vmt     = if ($metrics) { $metrics.RebalanceVMT } else { "NA" }
            occupied_vmt      = if ($metrics) { $metrics.OccupiedVMT } else { "NA" }
            vmt_per_served    = if ($metrics) { $metrics.VMTperServed } else { "NA" }
            elapsed_s         = "cached"
            exit_code         = 0
            results_dir       = $results_dir
        }
    }

    # ── Not completed yet: run the simulation ──

    # Build argument list: start with defaults, apply overrides
    $params = $DEFAULTS.Clone()
    foreach ($key in $Overrides.Keys) {
        $params[$key] = $Overrides[$key]
    }

    $args_list = @($THREADS)
    foreach ($key in $params.Keys) {
        $args_list += $key
        $args_list += "$($params[$key])"
    }
    $args_list += @(
        "VEHICLE_LIMIT",     "$Vehicles",
        "INITIAL_TIME",      "$InitTime",
        "FINAL_TIME",        "$FinalTime",
        "PIPELINE_MODE",     "$Mode",
        "RESULTS_DIRECTORY", "$results_dir"
    )

    $timestamp = Get-Date -Format "HH:mm:ss"
    Write-Host "[$timestamp] $run_id" -ForegroundColor Cyan -NoNewline

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & $PROG $args_list 2>&1 | Out-File -FilePath "$results_dir\stdout.log" -Encoding UTF8
    $exit_code = $LASTEXITCODE
    $sw.Stop()
    $elapsed = [math]::Round($sw.Elapsed.TotalSeconds, 1)

    $metrics = Extract-Metrics -ResultsDir $results_dir
    $script:run_count++

    if ($null -ne $metrics) {
        Write-Host "  -> ${elapsed}s  SR=$($metrics.ServiceRate)%  AW=$($metrics.AvgWaiting)s  SH=$($metrics.SharedRate)%" -ForegroundColor Green
    } else {
        Write-Host "  -> ${elapsed}s  FAILED exit=$exit_code" -ForegroundColor Red
    }
    Write-Progress-Status

    # Return result row
    return [PSCustomObject]@{
        tier              = $Tier
        mode              = $Mode
        vehicles          = $Vehicles
        time_window       = "${InitTime}-${FinalTime}"
        sweep_param       = $SweepParam
        sweep_value       = $SweepValue
        service_rate      = if ($metrics) { $metrics.ServiceRate } else { "NA" }
        avg_waiting       = if ($metrics) { $metrics.AvgWaiting } else { "NA" }
        avg_delay         = if ($metrics) { $metrics.AvgDelay } else { "NA" }
        shared_rate       = if ($metrics) { $metrics.SharedRate } else { "NA" }
        mean_passengers   = if ($metrics) { $metrics.MeanPassengers } else { "NA" }
        total_idle        = if ($metrics) { $metrics.TotalIdle } else { "NA" }
        total_rebalancing = if ($metrics) { $metrics.TotalRebalancing } else { "NA" }
        total_vmt         = if ($metrics) { $metrics.TotalVMT } else { "NA" }
        rebalance_vmt     = if ($metrics) { $metrics.RebalanceVMT } else { "NA" }
        occupied_vmt      = if ($metrics) { $metrics.OccupiedVMT } else { "NA" }
        vmt_per_served    = if ($metrics) { $metrics.VMTperServed } else { "NA" }
        elapsed_s         = $elapsed
        exit_code         = $exit_code
        results_dir       = $results_dir
    }
}

# ═══════════════════════════════════════════════════════════════════════════
$all_results = @()
$V = 200
$T0 = 70000
$T1 = 73000

Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host "  VALIDATION SUITE - PARAMETER TUNING AND EVALUATION" -ForegroundColor Magenta
Write-Host "  98 experiments, 3 tiers, 2 demand windows, Est. ~9.5 hours" -ForegroundColor Magenta
Write-Host "  Resume-enabled: re-run this script to continue from where" -ForegroundColor Magenta
Write-Host "  you left off. Completed runs are automatically skipped." -ForegroundColor Magenta
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta

# ═══════════════════════════════════════════════════════════════════════════
# TIER 1: Full Mode Comparison
# ═══════════════════════════════════════════════════════════════════════════
Write-Host ""
Write-Host "--- TIER 1: Full Mode Comparison [8 modes, V=$V] ---" -ForegroundColor White

$T1_MODES = @(
    "CENTRALIZED",
    "SEMI_CENTRALIZED",
    "SEMI_CENTRALIZED_CTA",
    "GEO_GRID",
    "GREEDY",
    "ABLATION_NO_ADAPTIVE",
    "ABLATION_NO_PHASE3",
    "ABLATION_KMEANS"
)

# Morning peak (07:00-07:30) — commuter demand
foreach ($mode in $T1_MODES) {
    $result = Run-Validation -Tier "T1_AM" -Mode $mode -Vehicles $V `
        -InitTime $T0 -FinalTime $T1
    $all_results += $result
}

# Evening peak (18:00-18:30) — highest demand per Alonso-Mora & Zalesak
Write-Host ""
Write-Host "--- TIER 1: Evening Peak [8 modes, V=$V, 18:00-18:30] ---" -ForegroundColor White
foreach ($mode in $T1_MODES) {
    $result = Run-Validation -Tier "T1_PM" -Mode $mode -Vehicles $V `
        -InitTime 180000 -FinalTime 183000
    $all_results += $result
}

# ═══════════════════════════════════════════════════════════════════════════
# TIER 2: Parameter Sensitivity Sweeps
# ═══════════════════════════════════════════════════════════════════════════

# ─── S1: SF_THRESHOLD ────────────────────────────────────────────────
Write-Host ""
Write-Host "--- TIER 2 / S1: SF_THRESHOLD Sweep ---" -ForegroundColor White

foreach ($sf in @(100, 200, 300, 400, 500)) {
    foreach ($mode in @("SEMI_CENTRALIZED", "SEMI_CENTRALIZED_CTA")) {
        $result = Run-Validation -Tier "T2_S1" -Mode $mode -Vehicles $V `
            -InitTime $T0 -FinalTime $T1 `
            -SweepParam "SF_THRESHOLD" -SweepValue "$sf" `
            -Overrides @{ SF_THRESHOLD = $sf }
        $all_results += $result
    }
}

# ─── S2: CLUSTER_MAX ─────────────────────────────────────────────────
Write-Host ""
Write-Host "--- TIER 2 / S2: CLUSTER_MAX Sweep ---" -ForegroundColor White

foreach ($cm in @(10, 15, 20, 25, 30)) {
    foreach ($mode in @("SEMI_CENTRALIZED", "SEMI_CENTRALIZED_CTA")) {
        $result = Run-Validation -Tier "T2_S2" -Mode $mode -Vehicles $V `
            -InitTime $T0 -FinalTime $T1 `
            -SweepParam "CLUSTER_MAX" -SweepValue "$cm" `
            -Overrides @{ CLUSTER_MAX = $cm }
        $all_results += $result
    }
}

# ─── S3: CLUSTER_TARGET ──────────────────────────────────────────────
Write-Host ""
Write-Host "--- TIER 2 / S3: CLUSTER_TARGET Sweep ---" -ForegroundColor White

foreach ($ct in @(5, 10, 15, 20, 30)) {
    $result = Run-Validation -Tier "T2_S3" -Mode "SEMI_CENTRALIZED" -Vehicles $V `
        -InitTime $T0 -FinalTime $T1 `
        -SweepParam "CLUSTER_TARGET" -SweepValue "$ct" `
        -Overrides @{ CLUSTER_TARGET = $ct }
    $all_results += $result
}

# ─── S4: MAX_WAITING ─────────────────────────────────────────────────
Write-Host ""
Write-Host "--- TIER 2 / S4: MAX_WAITING Sweep ---" -ForegroundColor White

foreach ($mw in @(120, 180, 300, 420, 600)) {
    foreach ($mode in @("CENTRALIZED", "SEMI_CENTRALIZED", "GREEDY")) {
        $result = Run-Validation -Tier "T2_S4" -Mode $mode -Vehicles $V `
            -InitTime $T0 -FinalTime $T1 `
            -SweepParam "MAX_WAITING" -SweepValue "$mw" `
            -Overrides @{ MAX_WAITING = $mw; MAX_DETOUR = [math]::Max(600, $mw * 2) }
        $all_results += $result
    }
}

# ─── S5: INTERVAL ────────────────────────────────────────────────────
Write-Host ""
Write-Host "--- TIER 2 / S5: INTERVAL Sweep ---" -ForegroundColor White

foreach ($iv in @(15, 30, 60, 120, 180)) {
    $result = Run-Validation -Tier "T2_S5" -Mode "SEMI_CENTRALIZED" -Vehicles $V `
        -InitTime $T0 -FinalTime $T1 `
        -SweepParam "INTERVAL" -SweepValue "$iv" `
        -Overrides @{ INTERVAL = $iv }
    $all_results += $result
}

# ═══════════════════════════════════════════════════════════════════════════
# TIER 3: Scalability with Optimal Config
# ═══════════════════════════════════════════════════════════════════════════
Write-Host ""
Write-Host "--- TIER 3: Scalability [Optimal vs Baselines] ---" -ForegroundColor White

# Find optimal SF_THRESHOLD and CLUSTER_MAX from T2 sweeps
# For now, use defaults — the analysis script will recommend updates
$OPTIMAL = @{
    SF_THRESHOLD  = 300
    CLUSTER_MAX   = 20
    CLUSTER_TARGET = 15
}

# Morning peak
foreach ($fleet in @(50, 100, 200, 500, 1000)) {
    foreach ($mode in @("SEMI_CENTRALIZED", "GEO_GRID", "GREEDY")) {
        $result = Run-Validation -Tier "T3_AM" -Mode $mode -Vehicles $fleet `
            -InitTime $T0 -FinalTime $T1 `
            -SweepParam "fleet_size" -SweepValue "$fleet" `
            -Overrides $OPTIMAL
        $all_results += $result
    }
    if ($fleet -le 200) {
        $result = Run-Validation -Tier "T3_AM" -Mode "CENTRALIZED" -Vehicles $fleet `
            -InitTime $T0 -FinalTime $T1 `
            -SweepParam "fleet_size" -SweepValue "$fleet" `
            -Overrides $OPTIMAL
        $all_results += $result
    }
}

# Evening peak
Write-Host ""
Write-Host "--- TIER 3: Scalability Evening Peak [18:00-18:30] ---" -ForegroundColor White
foreach ($fleet in @(50, 100, 200, 500, 1000)) {
    foreach ($mode in @("SEMI_CENTRALIZED", "GEO_GRID", "GREEDY")) {
        $result = Run-Validation -Tier "T3_PM" -Mode $mode -Vehicles $fleet `
            -InitTime 180000 -FinalTime 183000 `
            -SweepParam "fleet_size" -SweepValue "$fleet" `
            -Overrides $OPTIMAL
        $all_results += $result
    }
    if ($fleet -le 200) {
        $result = Run-Validation -Tier "T3_PM" -Mode "CENTRALIZED" -Vehicles $fleet `
            -InitTime 180000 -FinalTime 183000 `
            -SweepParam "fleet_size" -SweepValue "$fleet" `
            -Overrides $OPTIMAL
        $all_results += $result
    }
}

# ═══════════════════════════════════════════════════════════════════════════
# SAVE RESULTS
# ═══════════════════════════════════════════════════════════════════════════
Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta
Write-Host "  VALIDATION SUITE COMPLETE" -ForegroundColor Magenta
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Magenta

# Write combined CSV
$csv_path = "$OUT_DIR\all_results.csv"
$all_results | Export-Csv -Path $csv_path -NoTypeInformation -Encoding UTF8
Write-Host "Results saved: $csv_path" -ForegroundColor Green
Write-Host "Total runs: $($all_results.Count) ($script:skip_count resumed, $script:run_count fresh)" -ForegroundColor Green

# Write per-tier CSVs
foreach ($tier in @("T1_AM", "T1_PM", "T2_S1", "T2_S2", "T2_S3", "T2_S4", "T2_S5", "T3_AM", "T3_PM")) {
    $tier_results = $all_results | Where-Object { $_.tier -eq $tier }
    if ($tier_results.Count -gt 0) {
        $tier_csv = "$OUT_DIR\${tier}_results.csv"
        $tier_results | Export-Csv -Path $tier_csv -NoTypeInformation -Encoding UTF8
        Write-Host "  ${tier} - $($tier_results.Count) runs saved" -ForegroundColor Yellow
    }
}

# Mark suite as complete
Set-Content -Path $PROGRESS_FILE -Value "SUITE COMPLETE - $($all_results.Count) runs"
$total_elapsed = [math]::Round($script:suite_start.Elapsed.TotalMinutes, 1)
Write-Host ""
Write-Host "Total elapsed: ${total_elapsed} minutes" -ForegroundColor Green
Write-Host "To force re-run of a specific experiment, delete its results directory:" -ForegroundColor DarkGray
Write-Host "  Remove-Item -Recurse $OUT_DIR\<Tier>\<run_id>" -ForegroundColor DarkGray
Write-Host ""
Write-Host "Next: python analyze_validation.py" -ForegroundColor Cyan
