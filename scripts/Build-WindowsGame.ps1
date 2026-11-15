$ErrorActionPreference = 'Stop'
$questWorkspace = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $questWorkspace
try {
    & '.\.venv\Scripts\python.exe' -X utf8 '.\scripts\build_windows_game.py'
    if ($LASTEXITCODE -ne 0) { throw 'Windows game build failed.' }
}
finally { Pop-Location }
