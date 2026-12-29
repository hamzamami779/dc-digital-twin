# Step 2: apply DB fixes, install ML packages, train the overhead model, write predictions.
$ErrorActionPreference = 'Continue'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$env:PYTHONUNBUFFERED = "1"
Start-Transcript -Path "$Root\logs\step2_log.txt" -Force | Out-Null
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Fail($m) { Write-Host "`n[FAILED] $m" -ForegroundColor Red; Stop-Transcript | Out-Null; Read-Host "Press Enter to close"; exit 1 }
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Fail "Run RUN_STEP1.bat first (Python environment missing)." }

Step "1/4 Making sure the containers are running"
docker compose up -d 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "docker compose failed. Is Docker Desktop running?" }
for ($i = 0; $i -lt 60; $i++) { docker exec dctwin-db pg_isready -U dctwin -d dctwin *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 2 }

Step "2/4 Installing the ML packages (scikit-learn, matplotlib)"
& $py -m pip install -r requirements.txt -q 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "pip install failed." }

Step "3/4 Applying database fixes"
& $py tools\migrate.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Migration failed." }

Step "4/4 Training and evaluating the overhead model (a few minutes)"
& $py ml\train_overhead.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Training failed." }

Step "Done - plots are in the results folder; Grafana has a new 'Model' panel"
Start-Process "$Root\results"
Start-Process "http://localhost:3000/d/esif-overview?from=1725148800000&to=1756684800000"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
