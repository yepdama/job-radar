# Creates the daily scan task and the dashboard shortcuts for the current user.
# Run: powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1 [-Time 20:00]
param([string]$Time = "20:00")
$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Virtual environment not found: $pythonw" }

# Daily scan. Runs while you are signed in; a missed run starts when the PC is next available.
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-X utf8 main.py --log logs\scan.log" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "Job Radar Daily Scan" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Scans company career boards for new jobs" -Force | Out-Null
Write-Output "Scheduled 'Job Radar Daily Scan' every day at $Time."

# Shortcuts that open the dashboard without a terminal
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $link = $shell.CreateShortcut((Join-Path $folder "Job Radar.lnk"))
    $link.TargetPath = $pythonw
    $link.Arguments = "`"$(Join-Path $root 'dashboard.pyw')`""
    $link.WorkingDirectory = $root
    $link.Description = "Open the Job Radar dashboard"
    $link.Save()
    Write-Output "Created shortcut in $folder"
}
