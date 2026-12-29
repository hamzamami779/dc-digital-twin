# Step 4: analyse the Paris simulations, load them into the DB, refresh Grafana.
# (The 24 simulated years are already in results\sim\steps; see README to re-run them.)
$ErrorActionPreference = 'Continue'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$env:PYTHONUNBUFFERED = "1"
Start-Transcript -Path "$Root\logs\step4_log.txt" -Force | Out-Null
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Fail($m) { Write-Host "`n[FAILED] $m" -ForegroundColor Red; Stop-Transcript | Out-Null; Read-Host "Press Enter to close"; exit 1 }
$py = ".\.venv\Scripts\python.exe"
Step "1/4 Making sure the containers are running"
docker compose up -d 2>&1 | Out-Host
for ($i = 0; $i -lt 60; $i++) { docker exec dctwin-db pg_isready -U dctwin -d dctwin *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 2 }
Step "2/4 Creating the simulation tables"
& $py tools\migrate.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Migration failed." }
Step "3/4 Analysing the 24 simulated years and loading them"
& $py sim\analyze.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Analysis failed." }
Step "4/4 Restarting Grafana"
docker compose restart grafana 2>&1 | Out-Host
Start-Sleep -Seconds 12
Start-Process "$Root\results\sim"
Start-Process "http://localhost:3000/d/sim-paris?from=1735689600000&to=1767225600000"
Step "Done"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
