# Scheduled entry point: scrape, notify, and push the updated page to GitHub.
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "run.log"

function Write-Log($message) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $message" | Add-Content -Path $log -Encoding UTF8
}

# DISCORD_WEBHOOK_URL is read from the user environment variable.
$env:PAGE_URL = "https://middle429.github.io/tenniscourtscraper/"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8  # decode python output as UTF-8

try {
    git pull --rebase --quiet 2>&1 | Out-Null
    $output = & "$PSScriptRoot\.venv\Scripts\python.exe" main.py 2>&1
    $exit = $LASTEXITCODE
    $output | ForEach-Object { Write-Log $_ }
    if ($exit -ne 0) { throw "main.py exited with code $exit" }

    git add data/state.json docs/index.html
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit --quiet -m "Update availability" 2>&1 | Out-Null
        git push --quiet 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "git push failed" }
    }
    Write-Log "OK"
}
catch {
    Write-Log "ERROR: $_"
    exit 1
}
