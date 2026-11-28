$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (-not (Test-Path '.venv/Scripts/python.exe')) {
        py -3.12 -m venv .venv
        if ($LASTEXITCODE) { throw "Could not create the Python 3.12 environment." }
    }
    & ./.venv/Scripts/python.exe -m pip --isolated --disable-pip-version-check --no-cache-dir install -r requirements.lock
    if ($LASTEXITCODE) { throw "Dependency installation failed." }
    & ./.venv/Scripts/python.exe -m pip check
    if ($LASTEXITCODE) { throw "Dependency verification failed." }
}
finally { Pop-Location }
