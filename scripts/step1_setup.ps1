# Step 1 setup: starts TimescaleDB + Grafana, installs Python packages, loads ESIF.
# Everything shown here is also saved to setup_log.txt
$ErrorActionPreference = 'Continue'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
Start-Transcript -Path "$Root\logs\setup_log.txt" -Force | Out-Null

function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "`n[FAILED] $msg" -ForegroundColor Red; Stop-Transcript | Out-Null; Read-Host "Press Enter to close"; exit 1 }

Step "1/4 Starting TimescaleDB and Grafana (first time: a few minutes of downloads)"
docker compose up -d 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "docker compose failed. Is Docker Desktop open and 'Engine running'?" }

Step "2/4 Creating the Python environment and installing packages"
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $py = 'py' }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $py = 'python' }
if (-not $py) { Fail "Python not found. Install it from python.org (tick 'Add Python to PATH')." }
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $py -m venv .venv 2>&1 | Out-Host }
if (-not (Test-Path ".venv\Scripts\python.exe")) { Fail "Could not create the .venv environment." }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip -q 2>&1 | Out-Host
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "pip install failed." }

Step "3/4 Waiting for the database to be ready"
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    docker exec dctwin-db pg_isready -U dctwin -d dctwin *> $null
    if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $ok) { Fail "The database did not start in 2 minutes." }
Write-Host "Database ready."

Step "4/4 Loading the ESIF data (about 4.6 million rows, a few minutes)"
& .\.venv\Scripts\python.exe loader\load_esif.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Loading the data failed." }

Step "All done - opening Grafana (login admin / admin)"
Start-Process "http://localhost:3000/d/esif-overview"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
