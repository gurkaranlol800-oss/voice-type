# Builds the single-file VoiceTyper.exe.
#
# Heads up: this is a heavy build. It bundles the CUDA libraries (~1.8GB) and
# the Whisper model (~1.5GB) into one .exe, so expect ~10-20 min, several GB of
# temporary disk use, and a final file around 3GB. Requires the venv from
# install.ps1 and that the model has been downloaded once (run main.py from
# source first).

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$Py = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $Py)) { throw "venv not found. Run install.ps1 first." }

Write-Host "Installing PyInstaller into the venv..."
if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv pip install --python $Py pyinstaller
} else {
    & $Py -m pip install pyinstaller
}

Write-Host "Building VoiceTyper.exe (this takes a while)..."
& (Join-Path $ProjectRoot ".venv\Scripts\pyinstaller.exe") (Join-Path $ProjectRoot "voicetyper.spec") --noconfirm

$exe = Join-Path $ProjectRoot "dist\VoiceTyper.exe"
if (Test-Path $exe) {
    $sizeGb = [math]::Round((Get-Item $exe).Length / 1GB, 2)
    Write-Host ""
    Write-Host "Done -> $exe  ($sizeGb GB)"
} else {
    throw "Build finished but dist\VoiceTyper.exe was not produced. Check the PyInstaller output above."
}
