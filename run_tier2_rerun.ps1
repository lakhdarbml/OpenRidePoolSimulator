# ═══════════════════════════════════════════════════════════════════════════
# Re-execute INCOMPLETE Tier 2 sweep runs
#
# Deletes incomplete result directories and re-runs them with full 2h window.
# Uses INTERVAL=60, SF=300 as baseline (same as original Tier 1).
# Each sweep varies ONE parameter while keeping others at baseline.
#
# Usage:  powershell -ExecutionPolicy Bypass -File run_tier2_rerun.ps1
# Estimated time: ~38 hours total
# Resume-enabled: re-run to continue from where you left off
# ═══════════════════════════════════════════════════════════════════════════

$env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"

$PROG = ".\build\prog.exe"
$THREADS = 4
$OUT_DIR = "validation_results"

# ─── Baseline parameters (SAME as original Tier 1) ───────────────────
$BASELINE = @{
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

$V = 1000
$T0 = 70000
$T1 = 90000

# ─── Completion check ─────────────────────────────────────────────────
function Is-RunComplete {
    param([string]$ResultsDir, [int]$ExpectedEpochs = 120)
    $slog = "$ResultsDir\stdout.log"
    if (-not (Test-Path $slog)) { return $false }
    $count = (Select-String -Path $slog -Pattern "Updated simulation clock" -SimpleMatch).Count
    return $count -ge $ExpectedEpochs
}

function Extract-SR {
    param([string]$ResultsDir)
    $rlog = "$ResultsDir\results.log"
    if (-not (Test-Path $rlog)) { return "NA" }
    $content = Get-Content $rlog -Raw
    $matches = [regex]::Matches($content, "Service Rate\s+([\d.]+)")
    if ($matches.Count -gt 0) { return $matches[$matches.Count-1].Groups[1].Value }
    return "NA"
}

# ─── Single experiment runner ─────────────────────────────────────────
function Run-Experiment {
    param(
        [string]$Tier,
        [string]$RunId,
        [hashtable]$Overrides,
        [int]$ExpectedEpochs = 120
    )
    
    $results_dir = "$OUT_DIR\$Tier\$RunId"
    
    # Resume check
    if (Is-RunComplete -ResultsDir $results_dir -ExpectedEpochs $ExpectedEpochs) {
        $sr = Extract-SR -ResultsDir $results_dir
        Write-Host "[SKIP] $RunId -> SR=${sr}% (already complete)" -ForegroundColor DarkYellow
        return
    }
    
    # Delete incomplete results
    if (Test-Path $results_dir) {
        Remove-Item -Recurse -Force $results_dir
        Write-Host "  Deleted incomplete: $RunId" -ForegroundColor DarkGray
    }
    New-Item -ItemType Directory -Path $results_dir -Force | Out-Null
    
    # Build args with baseline + overrides
    $args_list = @($THREADS)
    $params = $BASELINE.Clone()
    foreach ($key in $Overrides.Keys) {
        $params[$key] = $Overrides[$key]
    }
    foreach ($key in $params.Keys) {
        $args_list += $key
        $args_list += "$($params[$key])"
    }
    $args_list += @(
        "VEHICLE_LIMIT",     "$V",
        "INITIAL_TIME",      "$T0",
        "FINAL_TIME",        "$T1",
        "PIPELINE_MODE",     "SEMI_CENTRALIZED",
        "RESULTS_DIRECTORY", "$results_dir"
    )
    
    $timestamp = Get-Date -Format "HH:mm:ss"
    Write-Host "[$timestamp] $RunId ..." -ForegroundColor Cyan -NoNewline
    
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & $PROG $args_list 2>&1 | Out-File -FilePath "$results_dir\stdout.log" -Encoding UTF8
    $sw.Stop()
    $elapsed = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    $elapsed | Out-File -FilePath "$results_dir\elapsed.txt" -Encoding UTF8
    
    $sr = Extract-SR -ResultsDir $results_dir
    Write-Host "  -> ${elapsed}s  SR=${sr}%" -ForegroundColor Green
}

# ═══════════════════════════════════════════════════════════════════════════
$suite_start = [System.Diagnostics.Stopwatch]::StartNew()

Write-Host ""
Write-Host "================================================================" -ForegroundColor Magenta
Write-Host "  TIER 2 RE-EXECUTION (incomplete runs only)" -ForegroundColor Magenta
Write-Host "  Baseline: INTERVAL=60, SF=300 (original Tier 1)" -ForegroundColor Magenta
Write-Host "  Resume-enabled: re-run to skip completed experiments" -ForegroundColor Magenta
Write-Host "================================================================" -ForegroundColor Magenta

# ─── S1: SF_THRESHOLD (1 incomplete: SF=100) ─────────────────────────
Write-Host ""
Write-Host "--- S1: SF_THRESHOLD ---" -ForegroundColor White
Run-Experiment -Tier "T2_S1" -RunId "T2_S1_SEMI_CENTRALIZED_V1000_SF_THRESHOLD_100" -Overrides @{ SF_THRESHOLD = 100 }

# ─── S2: CLUSTER_MAX (1 incomplete: CM=30) ───────────────────────────
Write-Host ""
Write-Host "--- S2: CLUSTER_MAX ---" -ForegroundColor White
Run-Experiment -Tier "T2_S2" -RunId "T2_S2_SEMI_CENTRALIZED_V1000_CLUSTER_MAX_30" -Overrides @{ CLUSTER_MAX = 30 }

# ─── S3: CLUSTER_TARGET (ALL 5 incomplete) ───────────────────────────
Write-Host ""
Write-Host "--- S3: CLUSTER_TARGET ---" -ForegroundColor White
foreach ($ct in @(5, 10, 15, 20, 30)) {
    Run-Experiment -Tier "T2_S3" -RunId "T2_S3_SEMI_CENTRALIZED_V1000_CLUSTER_TARGET_$ct" -Overrides @{ CLUSTER_TARGET = $ct }
}

# ─── S4: MAX_WAITING (2 SC incomplete: MW=420, MW=600) ───────────────
Write-Host ""
Write-Host "--- S4: MAX_WAITING (SC only) ---" -ForegroundColor White
foreach ($mw in @(420, 600)) {
    $md = [math]::Max($mw * 2, 600)
    Run-Experiment -Tier "T2_S4" -RunId "T2_S4_SEMI_CENTRALIZED_V1000_MAX_WAITING_$mw" -Overrides @{ MAX_WAITING = $mw; MAX_DETOUR = $md }
}

# ─── S5: INTERVAL (2 truly incomplete: IV=15, IV=30) ─────────────────
# IV=120 (60 epochs) and IV=180 (40 epochs) are actually CORRECT for 2h window
Write-Host ""
Write-Host "--- S5: INTERVAL ---" -ForegroundColor White
foreach ($iv in @(15, 30)) {
    $expected = [math]::Floor(7200 / $iv)
    Run-Experiment -Tier "T2_S5" -RunId "T2_S5_SEMI_CENTRALIZED_V1000_INTERVAL_$iv" -Overrides @{ INTERVAL = $iv } -ExpectedEpochs $expected
}

# ═══════════════════════════════════════════════════════════════════════════
$total_elapsed = [math]::Round($suite_start.Elapsed.TotalMinutes, 1)
Write-Host ""
Write-Host "================================================================" -ForegroundColor Magenta
Write-Host "  TIER 2 RE-EXECUTION COMPLETE" -ForegroundColor Magenta
Write-Host "  Total elapsed: ${total_elapsed} minutes" -ForegroundColor Magenta
Write-Host "================================================================" -ForegroundColor Magenta
