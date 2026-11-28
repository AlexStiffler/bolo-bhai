$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $settingsPath = Join-Path $env:LOCALAPPDATA 'Flow AI/settings.json'
    if ((Test-Path -LiteralPath '.ollama-local/runtime/ollama.exe') -and
        (Test-Path -LiteralPath $settingsPath)) {
        try {
            $settings = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
            if ($settings.ollama_model -and $settings.cleanup_provider -in @($null, "Ollama")) { & (Join-Path $PSScriptRoot 'start-ollama.ps1') }
        } catch {
            Write-Warning 'The project-local Ollama server could not start. Bolo Bhai can still use local formatting.'
        }
    }
    & ./.venv/Scripts/pythonw.exe -m app.main
}
finally { Pop-Location }
