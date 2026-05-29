# ---------------------------------------------------------------------------

# Multi-Run Statistical Validation — SAME parameters as Tier 1

#

# Runs SC with 5 different Louvain seeds using IDENTICAL parameters

# to the original Tier 1 validation (IV=60, SF=200 (optimal), 2h window).

#

# Usage:  powershell -ExecutionPolicy Bypass -File run_multirun.ps1

# Estimated time: ~21 hours for V=1000 AM (5 seeds x ~4h each)

# ---------------------------------------------------------------------------



$env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"



$PROG = ".\build\prog.exe"

$THREADS = 4

$OUT_DIR = "multirun_results"



New-Item -ItemType Directory -Path $OUT_DIR -Force | Out-Null



# --- Seeds ------------------------------------------------------------

$SEEDS = @(42, 123, 456, 789, 1024)



# --- Optimal parameters: INTERVAL=60, SF=200 (corrected S1 best) ----------------------

$DEFAULTS = @{

    INTERVAL        = 60

    RTV_TIMELIMIT   = 1000

    MAX_WAITING     = 300

    MAX_DETOUR      = 600

    SF_THRESHOLD    = 200

    CLUSTER_MAX     = 20

    CLUSTER_TARGET  = 15

    EMA_ALPHA       = 0.5

    TEMPORAL_WINDOW = 600

}



# --- Metric extraction -----------------------------------------------

function Extract-Metrics {

    param([string]$ResultsDir)

    $file = "$ResultsDir\results.log"

    if (-not (Test-Path $file)) { return $null }

    $content = Get-Content $file -Raw

    $lines = Get-Content $file



    $in_final = $false

    $final_block = @{}

    foreach ($line in $lines) {

        if ($line -match "FINAL SUMMARY") { $in_final = $true; continue }

        if ($in_final -and $line -match "^\s+(\S.*?)\s+([\d.\-]+)") {

            $final_block[$Matches[1].Trim()] = $Matches[2].Trim()

        }

    }



    $all_sr = [regex]::Matches($content, "Service Rate\s+([\d.]+)")

    $all_aw = [regex]::Matches($content, "Avg Waiting\s+([\d.]+)")

    $all_ad = [regex]::Matches($content, "Avg Delay\s+([\d.\-]+)")

    $all_sh = [regex]::Matches($content, "Shared rate\s+([\d.]+)")



    return @{

        ServiceRate = if ($final_block.ContainsKey("Service Rate")) { $final_block["Service Rate"] }

                      elseif ($all_sr.Count -gt 0) { $all_sr[$all_sr.Count-1].Groups[1].Value }

                      else { "NA" }

        AvgWaiting  = if ($all_aw.Count -gt 0) { $all_aw[$all_aw.Count-1].Groups[1].Value } else { "NA" }

        AvgDelay    = if ($all_ad.Count -gt 0) { $all_ad[$all_ad.Count-1].Groups[1].Value } else { "NA" }

        SharedRate  = if ($all_sh.Count -gt 0) { $all_sh[$all_sh.Count-1].Groups[1].Value } else { "NA" }

    }

}



function Is-RunComplete {

    param([string]$ResultsDir)

    $file = "$ResultsDir\results.log"

    if (-not (Test-Path $file)) { return $false }

    $content = Get-Content $file -Raw -ErrorAction SilentlyContinue

    if ($null -eq $content) { return $false }

    return $content.Contains("FINAL SUMMARY")

}



# ---------------------------------------------------------------------------

# CONFIGURATIONS — SAME as Tier 1

# ---------------------------------------------------------------------------



$CONFIGS = @(

    @{ Name = "SC_AM_V1000";  Mode = "SEMI_CENTRALIZED"; V = 1000; T0 = 70000;  T1 = 90000  },

    @{ Name = "SC_PM_V1000";  Mode = "SEMI_CENTRALIZED"; V = 1000; T0 = 180000; T1 = 200000 }

)



$total_runs = $CONFIGS.Count * $SEEDS.Count

$run_count = 0

$skip_count = 0

$suite_start = [System.Diagnostics.Stopwatch]::StartNew()



Write-Host ""

Write-Host "================================================================" -ForegroundColor Magenta

Write-Host "  MULTI-RUN STATISTICAL VALIDATION (Tier 1 parameters)" -ForegroundColor Magenta

Write-Host "  $($CONFIGS.Count) configs x $($SEEDS.Count) seeds = $total_runs runs" -ForegroundColor Magenta

Write-Host "  IV=60, SF=300, 2h window — SAME as original Tier 1" -ForegroundColor Magenta

Write-Host "  Resume-enabled: re-run to continue from where you left off" -ForegroundColor Magenta

Write-Host "================================================================" -ForegroundColor Magenta



$all_results = @()



foreach ($cfg in $CONFIGS) {

    Write-Host ""

    Write-Host "--- $($cfg.Name) [$($cfg.Mode), V=$($cfg.V)] ---" -ForegroundColor White



    foreach ($seed in $SEEDS) {

        $run_id = "$($cfg.Name)_seed$seed"

        $results_dir = "$OUT_DIR\$run_id"

        New-Item -ItemType Directory -Path $results_dir -Force | Out-Null



        # Resume check

        if (Is-RunComplete -ResultsDir $results_dir) {

            $metrics = Extract-Metrics -ResultsDir $results_dir

            $skip_count++

            $done = $run_count + $skip_count

            Write-Host "[SKIP] $run_id -> SR=$($metrics.ServiceRate)%" -ForegroundColor DarkYellow

            $all_results += [PSCustomObject]@{

                config       = $cfg.Name

                seed         = $seed

                service_rate = $metrics.ServiceRate

                avg_waiting  = $metrics.AvgWaiting

                avg_delay    = $metrics.AvgDelay

                shared_rate  = $metrics.SharedRate

                elapsed_s    = "cached"

            }

            continue

        }



        # Build args

        $args_list = @($THREADS)

        foreach ($key in $DEFAULTS.Keys) {

            $args_list += $key

            $args_list += "$($DEFAULTS[$key])"

        }

        $args_list += @(

            "VEHICLE_LIMIT",     "$($cfg.V)",

            "INITIAL_TIME",      "$($cfg.T0)",

            "FINAL_TIME",        "$($cfg.T1)",

            "PIPELINE_MODE",     "$($cfg.Mode)",

            "LOUVAIN_SEED",      "$seed",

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

        $run_count++

        $done = $run_count + $skip_count

        $pct = [math]::Round(100 * $done / $total_runs, 1)



        if ($null -ne $metrics) {

            Write-Host "  -> ${elapsed}s  SR=$($metrics.ServiceRate)%  AW=$($metrics.AvgWaiting)s" -ForegroundColor Green

        } else {

            Write-Host "  -> ${elapsed}s  FAILED exit=$exit_code" -ForegroundColor Red

        }

        Write-Host "  [$done/$total_runs = ${pct}%]" -ForegroundColor DarkGray



        $all_results += [PSCustomObject]@{

            config       = $cfg.Name

            seed         = $seed

            service_rate = if ($metrics) { $metrics.ServiceRate } else { "NA" }

            avg_waiting  = if ($metrics) { $metrics.AvgWaiting } else { "NA" }

            avg_delay    = if ($metrics) { $metrics.AvgDelay } else { "NA" }

            shared_rate  = if ($metrics) { $metrics.SharedRate } else { "NA" }

            elapsed_s    = $elapsed

        }

    }

}



# ---------------------------------------------------------------------------

# SAVE AND ANALYZE

# ---------------------------------------------------------------------------



$csv_path = "$OUT_DIR\multirun_results.csv"

$all_results | Export-Csv -Path $csv_path -NoTypeInformation -Encoding UTF8

Write-Host ""

Write-Host "================================================================" -ForegroundColor Magenta

Write-Host "  MULTI-RUN COMPLETE" -ForegroundColor Magenta

Write-Host "================================================================" -ForegroundColor Magenta

Write-Host "Results: $csv_path" -ForegroundColor Green



# Compute statistics per config

Write-Host ""

Write-Host "--- STATISTICAL SUMMARY ---" -ForegroundColor White

Write-Host ""



foreach ($cfg in $CONFIGS) {

    $cfg_results = $all_results | Where-Object { $_.config -eq $cfg.Name -and $_.service_rate -ne "NA" }

    if ($cfg_results.Count -eq 0) { continue }



    $sr_vals = $cfg_results | ForEach-Object { [double]$_.service_rate }

    $aw_vals = $cfg_results | ForEach-Object { [double]$_.avg_waiting }

    $sh_vals = $cfg_results | Where-Object { $_.shared_rate -ne "NA" } | ForEach-Object { [double]$_.shared_rate }



    $sr_mean = ($sr_vals | Measure-Object -Average).Average

    $aw_mean = ($aw_vals | Measure-Object -Average).Average

    $sr_min  = ($sr_vals | Measure-Object -Minimum).Minimum

    $sr_max  = ($sr_vals | Measure-Object -Maximum).Maximum



    # Standard deviation

    $sr_sq = 0; foreach ($v in $sr_vals) { $sr_sq += ($v - $sr_mean) * ($v - $sr_mean) }

    $sr_std = [math]::Sqrt($sr_sq / ($sr_vals.Count - 1))



    $aw_sq = 0; foreach ($v in $aw_vals) { $aw_sq += ($v - $aw_mean) * ($v - $aw_mean) }

    $aw_std = [math]::Sqrt($aw_sq / ($aw_vals.Count - 1))



    # 95% CI (t-distribution for n=5: t=2.776)

    $t_crit = 2.776

    $sr_ci = $t_crit * $sr_std / [math]::Sqrt($sr_vals.Count)

    $aw_ci = $t_crit * $aw_std / [math]::Sqrt($aw_vals.Count)



    $sh_mean = if ($sh_vals.Count -gt 0) { ($sh_vals | Measure-Object -Average).Average } else { 0 }



    Write-Host "$($cfg.Name):" -ForegroundColor Cyan

    $sr_line = "  SR: {0:F2} +/- {1:F2} pp  (95pct CI: [{2:F2}, {3:F2}])  range=[{4:F2}, {5:F2}]  std={6:F2}" -f $sr_mean, $sr_ci, ($sr_mean - $sr_ci), ($sr_mean + $sr_ci), $sr_min, $sr_max, $sr_std

    Write-Host $sr_line -ForegroundColor Green

    $aw_line = "  AW: {0:F1} +/- {1:F1}s  Shared: {2:F1}pct  n={3}" -f $aw_mean, $aw_ci, $sh_mean, $sr_vals.Count

    Write-Host $aw_line

    Write-Host ""

}



$total_elapsed = [math]::Round($suite_start.Elapsed.TotalMinutes, 1)

Write-Host "Total elapsed: ${total_elapsed} minutes" -ForegroundColor Green

