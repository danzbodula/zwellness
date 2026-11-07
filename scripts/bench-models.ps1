# Benchmarks models on this GPU, recording speed with peak VRAM and RAM.
# llama-bench uses synthetic tokens, so no real text is involved.
# Usage: bench-models.ps1 -File <gguf in models\> -Label <name> [-Ngl 99] [-Depths 0,4096]
param(
    [Parameter(Mandatory)][string]$File,
    [Parameter(Mandatory)][string]$Label,
    [int]$Ngl = 99,
    [string]$Depths = '0,4096'
)
$ErrorActionPreference = 'Stop'

$root = Split-Path $PSScriptRoot -Parent
$bench = Join-Path $root 'runtime\llama-b12189\llama-bench.exe'
$results = Join-Path $root 'eval\results'
New-Item -ItemType Directory -Force $results | Out-Null
$rawPath = Join-Path $results '_bench-raw.json'
$errPath = Join-Path $results '_bench-err.txt'

function Get-VramUsed {
    [int](& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
}

$baseline = Get-VramUsed
$benchArgs = @(
    '-m', "`"$(Join-Path $root "models\$File")`"", '-ngl', $Ngl, '-fa', 'on', '-t', '6',
    '-p', '512', '-n', '128', '-d', $Depths, '-r', '3', '-o', 'json'
)
$proc = Start-Process -FilePath $bench -ArgumentList $benchArgs -NoNewWindow -PassThru `
    -RedirectStandardOutput $rawPath -RedirectStandardError $errPath

$peakVram = $baseline
[long]$peakRam = 0
$handle = $proc.Handle  # reading Handle keeps ExitCode available after exit
while (-not $proc.HasExited) {
    $peakVram = [Math]::Max($peakVram, (Get-VramUsed))
    $proc.Refresh()
    if (-not $proc.HasExited) { $peakRam = [Math]::Max($peakRam, $proc.WorkingSet64) }
    Start-Sleep -Milliseconds 500
}
$proc.WaitForExit()

if ($proc.ExitCode -ne 0) {
    Write-Output "$Label ngl=$Ngl FAILED, exit $($proc.ExitCode)"
    Get-Content $errPath -Tail 5
    exit 1
}

$rows = Get-Content $rawPath -Raw | ConvertFrom-Json
foreach ($r in $rows) {
    $kind = if ($r.n_prompt -gt 0) { "prompt" } else { "generate" }
    $record = [ordered]@{
        label = $Label; file = $File; ngl = $Ngl; kind = $kind; depth = $r.n_depth
        tokens_per_second = [Math]::Round($r.avg_ts, 1)
        peak_vram_mib = $peakVram; baseline_vram_mib = $baseline
        peak_ram_gib = [Math]::Round($peakRam / 1GB, 2)
    }
    $record | ConvertTo-Json -Compress | Add-Content (Join-Path $results 'm3-benchmark.jsonl') -Encoding utf8
    Write-Output ("{0} | ngl {1} | {2} @depth {3}: {4} tok/s" -f $Label, $Ngl, $kind, $r.n_depth, $record.tokens_per_second)
}
Write-Output ("{0} | ngl {1} | peak VRAM {2} MiB (baseline {3}) | peak RAM {4} GiB" -f $Label, $Ngl, $peakVram, $baseline, [Math]::Round($peakRam / 1GB, 2))
Remove-Item $rawPath, $errPath
