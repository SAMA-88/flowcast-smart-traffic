# Run the collector once on this laptop with the values in .env (SINK=file until Azure is ready).
# Task Scheduler calls this every 15 minutes. Output is appended to scripts/out/collector.log.
#
# Create the task (runs at :01, :16, :31, :46 while you are logged on):
#   schtasks /Create /TN "Flowcast collector" /SC MINUTE /MO 15 /ST 00:01 /F /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"<repo>\scripts\run_collector_local.ps1\""
# Stop / remove it:
#   schtasks /End /TN "Flowcast collector"      schtasks /Delete /TN "Flowcast collector" /F

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

Get-Content (Join-Path $repo ".env") | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { Set-Item "env:$($matches[1])" $matches[2] }
}
$env:PYTHONPATH = Join-Path $repo "collector\src"

$outDir = Join-Path $repo "scripts\out"
New-Item -ItemType Directory -Force $outDir | Out-Null
$log = Join-Path $outDir "collector.log"

"=== $(Get-Date -Format s) local" | Out-File $log -Append -Encoding utf8
python -m collector.main *>&1 | Out-File $log -Append -Encoding utf8
"exit=$LASTEXITCODE" | Out-File $log -Append -Encoding utf8
exit $LASTEXITCODE
