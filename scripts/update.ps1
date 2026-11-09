<#
Puts the latest code live: checks it, builds the app, and restarts the backend. Her Mac needs nothing: it loads
the app from this PC through the tunnel, so reloading Safari shows the change.

Usage:
  update.cmd                          # test, build, restart (fake data)
  update.cmd -Commit "What changed"   # the same, and commit the work first
  update.cmd -SkipTests               # when you've just run them

Steps, in order, stopping at the first failure:
  1. uv sync                    (dependencies)
  2. pytest                     (all tests, including the guards)
  3. npm run build              (the app, into ui\dist)
  4. git commit                 (only with -Commit)
  5. restart the backend        (hidden, logging to logs\backend.log; listens on 127.0.0.1 only)
#>
param(
    [string] $Commit = "",
    [switch] $SkipTests,
    [ValidateSet("dev", "prod")] [string] $Environment = "dev"
)
$ErrorActionPreference = "Stop"
$root = "C:\MomLLM"
Set-Location $root
$env:MOMLLM_ENV = $Environment
$env:Path = "$root\runtime\node;$env:Path"

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host ""; Write-Host "Stopped: $text" -ForegroundColor Red; exit 1 }

Step "Dependencies"
uv sync --quiet
if ($LASTEXITCODE -ne 0) { Fail "uv sync failed." }

if (-not $SkipTests) {
    Step "Tests"
    $env:MOMLLM_ENV = "dev"  # tests always use fake data
    uv run pytest -q
    if ($LASTEXITCODE -ne 0) { Fail "a test failed, so nothing was changed. Fix it and run update again." }
    $env:MOMLLM_ENV = $Environment
}

Step "Web-search engine"
# Her account runs the engine from runtime\websearch, which both accounts can read. The developer edits the working
# copy in OneDrive; a newer one is copied over here. Nothing is copied back.
$engineSource = "C:\Users\danzb\OneDrive\Documents\deepseek-harness\default-workspace"
$engineTarget = "$root\runtime\websearch"
if (Test-Path "$engineSource\qwen-websearch.ps1") {
    New-Item -ItemType Directory -Force $engineTarget | Out-Null
    foreach ($file in "qwen-websearch.ps1", "websearch.config.json") {
        $from = Get-Item "$engineSource\$file" -ErrorAction SilentlyContinue
        $to = Get-Item "$engineTarget\$file" -ErrorAction SilentlyContinue
        if ($from -and (-not $to -or $from.LastWriteTime -gt $to.LastWriteTime)) {
            Copy-Item $from.FullName $engineTarget -Force
            Write-Host "Updated $file"
        }
    }
} else { Write-Host "No working copy found; keeping the one in runtime\websearch." }

Step "Building the app"
Push-Location "$root\ui"
npm run build --silent
$built = $LASTEXITCODE
Pop-Location
if ($built -ne 0) { Fail "the app didn't build." }

if ($Commit) {
    Step "Committing"
    git add -A
    git commit -q -m $Commit
    if ($LASTEXITCODE -ne 0) { Write-Host "Nothing new to commit." }
    else { git log --oneline -1 }
}

Step "Restarting the backend"
$listening = Get-NetTCPConnection -LocalPort 8930 -State Listen -ErrorAction SilentlyContinue
foreach ($conn in $listening) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)"
    if (-not $proc) { continue }
    try { $owner = (Invoke-CimMethod -InputObject $proc -MethodName GetOwner).User }
    catch { continue }  # it exited between the listener check and this call
    if ($owner -ne $env:USERNAME) {
        Fail "the backend is running in the '$owner' account. Restart it there (sign out and in, or run update in that account)."
    }
    Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    Stop-Process -Id $proc.ParentProcessId -Force -ErrorAction SilentlyContinue
}
Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" | ForEach-Object {
    try { $owner = (Invoke-CimMethod -InputObject $_ -MethodName GetOwner).User }
    catch { return }  # it exited while the model server was being stopped
    if ($owner -eq $env:USERNAME) { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

$settingsRoot = if ($Environment -eq "dev") { "$root\dev-data" } else { "C:\MomLLM-Data" }
$logs = "$settingsRoot\logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$command = "set MOMLLM_ENV=$Environment&& `"$root\.venv\Scripts\momllm.exe`" serve >> `"$logs\backend.log`" 2>&1"
Start-Process cmd.exe -ArgumentList "/c", $command -WindowStyle Hidden -WorkingDirectory $root

$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {
    try {
        $response = Invoke-WebRequest "http://127.0.0.1:8930/" -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            Write-Host ""
            Write-Host "Z Wellness is live at http://127.0.0.1:8930 ($Environment)." -ForegroundColor Green
            Write-Host "On the Mac, reload the page in Safari to see the changes."
            exit 0
        }
    } catch { Start-Sleep -Milliseconds 500 }
}
Fail "the backend didn't start within a minute. See $logs\backend.log"
