# Restarts Grafana so it rereads the dashboard files, and logs what it sees.
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "logs\restart_grafana_log.txt"
"--- file seen inside the container ---" | Out-File $log -Encoding utf8
docker exec dctwin-grafana sh -c "ls -la /var/lib/grafana/dashboards; grep -c 'Model: overhead' /var/lib/grafana/dashboards/esif-overview.json" 2>&1 | Out-File $log -Append -Encoding utf8
docker compose restart grafana 2>&1 | Out-File $log -Append -Encoding utf8
Start-Sleep -Seconds 12
"--- provisioning log ---" | Out-File $log -Append -Encoding utf8
docker logs dctwin-grafana --since 1m 2>&1 | Select-String -Pattern "provision|dashboard|error" | Out-File $log -Append -Encoding utf8
Start-Process "http://localhost:3000/d/esif-overview?from=1725148800000&to=1756684800000"
