# One-time setup: creates a Python 3.11 venv and installs pinned dependencies.
#
# Prefers `uv` to create the venv, since on this machine `py -3.11` does not
# resolve the installed 3.11.15 interpreter (it's uv-managed and tagged
# "Astral/CPython3.11.15", not the standard "3.11" tag that `py` expects).
# Falls back to parsing `py -0p` directly if `uv` isn't available.

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$VenvPath = Join-Path $ProjectRoot ".venv"

if (Get-Command uv -ErrorAction SilentlyContinue) {
    Write-Host "Using uv to create the venv..."
    uv venv --python 3.11 $VenvPath
    uv pip install --python (Join-Path $VenvPath "Scripts\python.exe") -r (Join-Path $ProjectRoot "requirements.txt")
} else {
    Write-Host "uv not found; falling back to 'py -0p' to locate a Python 3.11.x interpreter..."
    $pyList = py -0p
    $line = $pyList | Select-String "3\.11" | Select-Object -First 1
    if (-not $line) {
        throw "No Python 3.11.x interpreter found via 'py -0p'. Install one (e.g. 'uv python install 3.11') and re-run."
    }
    $PyExe = ($line -split '\s+')[-1]
    Write-Host "Using interpreter: $PyExe"
    & $PyExe -m venv $VenvPath
    & (Join-Path $VenvPath "Scripts\python.exe") -m pip install --upgrade pip
    & (Join-Path $VenvPath "Scripts\python.exe") -m pip install -r (Join-Path $ProjectRoot "requirements.txt")
}

Write-Host ""
Write-Host "Done."
Write-Host "Test it first with:      .venv\Scripts\python.exe main.py"
Write-Host "Find your mic index with: .venv\Scripts\python.exe list_devices.py"
Write-Host "Enable autostart with:    .\setup_startup_shortcut.ps1"
