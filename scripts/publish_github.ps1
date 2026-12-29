# Publishes this folder to a GitHub repository (only the files allowed by .gitignore: ~60 files, ~2 MB).
# Usage: PUBLISH_GITHUB.bat  -> commits and pushes to github.com/hamzamami779/dc-digital-twin.
# The first push opens a GitHub sign-in window in your browser (Git Credential Manager): sign in there.
$ErrorActionPreference = 'Continue'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
function Fail($m) { Write-Host "`n[FAILED] $m" -ForegroundColor Red; try { Stop-Transcript | Out-Null } catch {}; Read-Host "Press Enter to close"; exit 1 }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "Git is not installed. Install 'Git for Windows' from https://git-scm.com/download/win (default options), then run this again." -ForegroundColor Yellow
    Start-Process "https://git-scm.com/download/win"
    Read-Host "Press Enter to close"; exit 1
}
$user = "hamzamami779"
$repo = "dc-digital-twin"
Start-Transcript -Path "$Root\logs\publish_log.txt" -Force | Out-Null
$url = "https://github.com/$user/$repo.git"

if (-not (Test-Path ".git")) { git init -b main 2>&1 | Out-Host }
git config user.name "Hamza Mami"
git config user.email "$user@users.noreply.github.com"   # keeps your real e-mail private
git add -A 2>&1 | Out-Host
$msg = if (git rev-parse --verify HEAD 2>$null) { "Update " + (Get-Date -Format "yyyy-MM-dd HH:mm") } else { "Data center digital twin: real data pipeline, ML models, EnergyPlus simulation" }
git commit -m $msg 2>&1 | Out-Host
Write-Host "`nFiles in the repository:" -ForegroundColor Cyan
git ls-files | Measure-Object | ForEach-Object { Write-Host "  $($_.Count) files" }

if (git remote) { git remote set-url origin $url } else { git remote add origin $url }
Write-Host "`nPushing to $url (a GitHub sign-in window may open)..." -ForegroundColor Cyan
git push -u origin main 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { Fail "Push failed. Check that the empty repository https://github.com/$user/$repo exists (create it on github.com/new, without README) and that you signed in." }
Write-Host "`nDone: https://github.com/$user/$repo" -ForegroundColor Green
Start-Process "https://github.com/$user/$repo"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
