# Step 3: load Frontier into the DB, train/evaluate the model, refresh Grafana dashboards.
$ErrorActionPreference = 'Continue'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$env:PYTHONUNBUFFERED = "1"
Start-Transcript -Path "$Root\logs\step3_log.txt" -Force | Out-Null
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Fail($m) { Write-Host "`n[FAILED] $m" -ForegroundColor Red; Stop-Transcript | Out-Null; Read-Host "Press Enter to close"; exit 1 }
$py = ".\.venv\Scripts\python.exe"
Step "1/4 Making sure the containers are running"
docker compose up -d 2>&1 | Out-Host
for ($i = 0; $i -lt 60; $i++) { docker exec dctwin-db pg_isready -U dctwin -d dctwin *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 2 }
Step "2/4 Creating the Frontier tables"
& $py tools\migrate.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Migration failed." }
Step "3/4 Loading Frontier and training the model"
& $py ml\frontier.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Frontier step failed." }
Step "4/4 Restarting Grafana to load the new dashboard"
docker compose restart grafana 2>&1 | Out-Host
Start-Sleep -Seconds 12
Start-Process "http://localhost:3000/d/frontier-overview?from=1672531200000&to=1704067200000"
Step "Done"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
