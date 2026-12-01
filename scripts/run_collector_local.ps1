# Run the collector once on this laptop with the values in .env (SINK=file until Azure is ready).
# Task Scheduler calls this every 15 minutes. Output is appended to scripts/out/collector.log.
#
# Create the task (runs at :01, :16, :31, :46 while you are logged on). Run these lines in PowerShell
# from the repo root. conhost --headless keeps the console window from flashing every run.
#   $script  = (Resolve-Path .\scripts\run_collector_local.ps1).Path
#   $action  = New-ScheduledTaskAction -Execute "conhost.exe" -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
#   $trigger = New-ScheduledTaskTrigger -Once -At "00:01" -RepetitionInterval (New-TimeSpan -Minutes 15)
#   Register-ScheduledTask -TaskName "Flowcast collector" -Action $action -Trigger $trigger -Force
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
