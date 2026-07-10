# Creates (or removes, with -Remove) a shortcut in the per-user Windows
# Startup folder so Voice Typer launches silently at login. No admin rights
# needed -- the per-user Startup folder is writable by the logged-in user.
#
# Uses pythonw.exe (not python.exe) as the target so no console window ever
# appears. Run this only after you've manually verified main.py works (see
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

$PythonwPath = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$MainPy = Join-Path $ProjectRoot "main.py"

if (-not (Test-Path $PythonwPath)) {
    throw "pythonw.exe not found at $PythonwPath. Run install.ps1 first."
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
