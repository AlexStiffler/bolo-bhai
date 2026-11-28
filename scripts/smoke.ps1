$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    New-Item -ItemType Directory -Force .pytest_cache | Out-Null
    $flowFixture = Join-Path (Resolve-Path .pytest_cache) flow-synthetic.wav
    Add-Type -AssemblyName System.Speech
    $flowVoice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
    try {
        $flowVoice.SetOutputToWaveFile($flowFixture)
        $flowVoice.Speak("The meeting starts at three in the afternoon.")
    }
    finally { $flowVoice.Dispose() }
    try {
        & ./.venv/Scripts/python.exe -m tests.windows_smoke $flowFixture
        if ($LASTEXITCODE) { throw "Windows integration smoke test failed." }
    }
    finally { Remove-Item -LiteralPath $flowFixture -ErrorAction SilentlyContinue }
}
finally { Pop-Location }
