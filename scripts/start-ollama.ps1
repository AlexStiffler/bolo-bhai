$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $project '.ollama-local'
$executable = Join-Path $runtime 'runtime/ollama.exe'
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
    throw "Portable Ollama runtime was not found in $runtime."
}

$listeners = @(Get-NetTCPConnection -State Listen -LocalPort 11434 -ErrorAction SilentlyContinue)
if ($listeners.Count) {
    foreach ($listener in $listeners) {
        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ($listener.LocalAddress -ne '127.0.0.1' -or -not $owner -or $owner.Path -ne $executable) {
            throw 'Port 11434 is already in use by a different service or network binding.'
        }
    }
    return
}

$settings = @{
    OLLAMA_HOST = '127.0.0.1:11434'
    OLLAMA_NO_CLOUD = '1'
    OLLAMA_MODELS = (Join-Path $runtime 'models')
    OLLAMA_DEBUG = 'false'
    OLLAMA_DEBUG_LOG_REQUESTS = 'false'
}
$previous = @{}
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
    $server = Start-Process -FilePath $executable -ArgumentList 'serve' -WindowStyle Hidden -PassThru -WorkingDirectory $runtime -RedirectStandardOutput (Join-Path $runtime 'server.stdout.log') -RedirectStandardError (Join-Path $runtime 'server.stderr.log')
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}

$deadline = [DateTime]::UtcNow.AddSeconds(20)
do {
    if ($server.HasExited) { throw 'Ollama stopped before opening the local port. Check the runtime log.' }
    $listener = Get-NetTCPConnection -State Listen -LocalAddress '127.0.0.1' -LocalPort 11434 -ErrorAction SilentlyContinue
    if ($listener.OwningProcess -eq $server.Id) { return }
    Start-Sleep -Milliseconds 250
} while ([DateTime]::UtcNow -lt $deadline)
throw 'Ollama did not open its local port within 20 seconds.'

