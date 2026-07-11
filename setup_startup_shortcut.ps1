# Creates (or removes, with -Remove) a shortcut in the per-user Windows
# Startup folder so Voice Typer launches silently at login. No admin rights
# needed -- the per-user Startup folder is writable by the logged-in user.
#
# Targets the BASE interpreter's pythonw.exe directly (path read from
# .venv\pyvenv.cfg's "home" key), NOT .venv\Scripts\pythonw.exe. Reason: on
# a `uv`-created venv, .venv\Scripts\pythonw.exe is a small shim that was
# found (via live process-ancestry testing) to re-exec the base install's
# CONSOLE-subsystem python.exe instead of its own windowless pythonw.exe --
# silently attaching a real console to the process. Closing that console
# then kills the whole app. Launching the base install's genuine pythonw.exe
# directly avoids the shim entirely; main.py adds its own venv's
# site-packages to sys.path at startup so the venv's dependencies (faster-
# whisper, ctranslate2, etc.) are still found correctly.
#
# Run this only after you've manually verified main.py works (see
# README.md) -- once autostart is enabled, the only way to see errors is
# logs\voice-typer.log, since there's no console attached.

param(
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "VoiceTyper.lnk"

if ($Remove) {
    if (Test-Path $ShortcutPath) {
        Remove-Item $ShortcutPath -Force
        Write-Host "Removed autostart shortcut: $ShortcutPath"
    } else {
        Write-Host "No autostart shortcut found at: $ShortcutPath"
    }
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

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonwPath
$Shortcut.Arguments = '"' + $MainPy + '"'
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "Voice Typer - offline dictation (background)"
$Shortcut.Save()

Write-Host "Autostart shortcut created: $ShortcutPath"
Write-Host "It will launch silently at your next login."
Write-Host "To undo: .\setup_startup_shortcut.ps1 -Remove"
