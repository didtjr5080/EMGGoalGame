param([int]$Port = 8766)
$ErrorActionPreference = 'Stop'
$questRoot = Split-Path -Parent $PSScriptRoot
$questPython = Join-Path $questRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $questPython)) { throw 'Run scripts/Setup-Live.ps1 first.' }
Push-Location -LiteralPath $questRoot
try {
    & $questPython -X utf8 -m emg_game serve --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'Game exited with an error.' }
}
finally { Pop-Location }
