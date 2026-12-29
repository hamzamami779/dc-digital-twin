# Daily start: (re)starts TimescaleDB + Grafana without reloading data, then opens the dashboard.
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
Write-Host "Starting / updating the containers..." -ForegroundColor Cyan
docker compose up -d 2>&1 | Tee-Object -FilePath "$Root\logs\start_log.txt" | Out-Host
if ($LASTEXITCODE -ne 0) { Write-Host "[FAILED] Is Docker Desktop open and 'Engine running'?" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
for ($i = 0; $i -lt 60; $i++) { docker exec dctwin-db pg_isready -U dctwin -d dctwin *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep -Seconds 2 }
docker exec dctwin-db sh -c "df -h /dev/shm | tail -1" 2>&1 | Tee-Object -Append -FilePath "$Root\logs\start_log.txt" | Out-Host
Start-Process "http://localhost:3000/d/esif-overview"
Write-Host "Done. Grafana is open in your browser." -ForegroundColor Green
Start-Sleep -Seconds 5
