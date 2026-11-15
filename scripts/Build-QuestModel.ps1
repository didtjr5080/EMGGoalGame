param([string]$BlenderPath = '')

$ErrorActionPreference = 'Stop'
$questWorkspace = Split-Path -Parent $PSScriptRoot
if (-not $BlenderPath) {
    $questBlenderCommand = Get-Command blender -ErrorAction SilentlyContinue
    if ($questBlenderCommand) { $BlenderPath = $questBlenderCommand.Source }
}
if (-not $BlenderPath) {
    $questBlenderInstall = Get-ChildItem 'C:\Program Files\Blender Foundation' -Filter blender.exe -File -Recurse -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($questBlenderInstall) { $BlenderPath = $questBlenderInstall.FullName }
}
if (-not $BlenderPath -or -not (Test-Path -LiteralPath $BlenderPath -PathType Leaf)) {
    throw 'Blender not found. Install: winget install --id BlenderFoundation.Blender --exact . Or pass -BlenderPath with the full path to blender.exe.'
}
Push-Location -LiteralPath $questWorkspace
try {
    & $BlenderPath --background --factory-startup --python-exit-code 1 --python '.\scripts\build_scanned_hand.py'
    if ($LASTEXITCODE -ne 0) { throw 'Scan remodeling failed; the previous model was not replaced.' }
    if (-not (Test-Path '.\emg_game\static\models\scanned_grip.json')) { throw 'Model output missing.' }
    Write-Host 'Model generated. Inspect results\modeling\scanned_grip\clasp.png and hand_front.png before use.'
    Write-Host 'No model training, game or server was run.'
}
finally { Pop-Location }
