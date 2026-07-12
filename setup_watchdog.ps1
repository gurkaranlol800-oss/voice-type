# Creates (or removes, with -Remove) a Task Scheduler task that attempts to
# launch Voice Typer every 5 minutes. No admin rights needed -- this creates
# a per-user task, same privilege level as the Startup-folder shortcut.
#
# This is intentionally safe to run unconditionally: main.py holds a named
# Win32 mutex for its whole lifetime and exits immediately (before any
# DLL/model setup) if another instance already holds it. So on almost every
# 5-minute tick, this just launches a process that instantly no-ops and
# exits -- the watchdog only does real work on the rare tick where the app
# genuinely isn't running (hasn't started yet after boot, crashed, or was
# accidentally quit from the tray icon).
#
# Targets the BASE interpreter's pythonw.exe directly (see
# setup_startup_shortcut.ps1 for why -- .venv\Scripts\pythonw.exe is a `uv`
# shim that was found to attach a real console to the process).

param(
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$TaskName = "VoiceTyperWatchdog"

if ($Remove) {
    schtasks /delete /tn $TaskName /f 2>$null | Out-Null
    Write-Host "Removed watchdog task: $TaskName"
    return
}

$PyvenvCfg = Join-Path $ProjectRoot ".venv\pyvenv.cfg"
$MainPy = Join-Path $ProjectRoot "main.py"

if (-not (Test-Path $PyvenvCfg)) {
    throw ".venv\pyvenv.cfg not found. Run install.ps1 first."
}

$HomeLine = Get-Content $PyvenvCfg | Where-Object { $_ -match '^\s*home\s*=\s*(.+)$' }
if (-not $HomeLine) {
    throw "Could not find a 'home' entry in $PyvenvCfg"
}
$BaseInterpreterDir = ($HomeLine -replace '^\s*home\s*=\s*', '').Trim()
$PythonwPath = Join-Path $BaseInterpreterDir "pythonw.exe"

if (-not (Test-Path $PythonwPath)) {
    throw "Base interpreter's pythonw.exe not found at $PythonwPath (from .venv\pyvenv.cfg)."
}

schtasks /delete /tn $TaskName /f 2>$null | Out-Null
schtasks /create /tn $TaskName /tr "`"$PythonwPath`" `"$MainPy`"" /sc minute /mo 5 /f | Out-Null

Write-Host "Watchdog task created: $TaskName (checks every 5 minutes)"
Write-Host "To undo: .\setup_watchdog.ps1 -Remove"
