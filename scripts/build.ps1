param([string]$ModelPath)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
$previousModel = $env:BOLOBHAI_BUILD_MODEL
try {
    if (-not $ModelPath) {
        $cache = Join-Path $env:USERPROFILE '.cache/huggingface/hub/models--Systran--faster-whisper-base'
        $revision = (Get-Content -LiteralPath (Join-Path $cache 'refs/main') -Raw).Trim()
        $ModelPath = Join-Path $cache "snapshots/$revision"
    }
    $env:BOLOBHAI_BUILD_MODEL = (Resolve-Path -LiteralPath $ModelPath).Path
    foreach ($file in 'config.json','model.bin','tokenizer.json','vocabulary.txt') {
        if (-not (Test-Path -LiteralPath (Join-Path $env:BOLOBHAI_BUILD_MODEL $file) -PathType Leaf)) {
            throw "The base model folder is missing $file."
        }
    }
    & ./.venv/Scripts/python.exe -m PyInstaller --noconfirm scripts/BoloBhai.spec
    if ($LASTEXITCODE) { throw 'BoloBhai packaging failed.' }
    Copy-Item -LiteralPath 'scripts/START HERE.txt' -Destination 'dist/BoloBhai/START HERE.txt'
    Copy-Item -LiteralPath 'scripts/licenses' -Destination 'dist/BoloBhai/licenses' -Recurse
    & ./.venv/Scripts/python.exe scripts/package_release.py
    if ($LASTEXITCODE) { throw 'Could not create the portable ZIP.' }
    & (Join-Path $PSScriptRoot 'build_launcher.ps1')
}
finally {
    $env:BOLOBHAI_BUILD_MODEL = $previousModel
    Pop-Location
}
