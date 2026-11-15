$ErrorActionPreference = 'Stop'
$questRoot = Split-Path -Parent $PSScriptRoot
$questPython = Join-Path $questRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $questPython)) {
    & python -m venv (Join-Path $questRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create game Python environment.' }
}
& $questPython -m pip install -r (Join-Path $questRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Game dependency installation failed.' }
& $questPython (Join-Path $PSScriptRoot 'download_pose_model.py')
if ($LASTEXITCODE -ne 0) { throw 'Pose model download failed.' }
