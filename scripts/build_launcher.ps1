$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $zip = (Resolve-Path -LiteralPath 'dist/BoloBhai-Windows-x64.zip').Path
    $digest = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    $working = Join-Path (Get-Location).Path 'build/BoloBhai'
    New-Item -ItemType Directory -Force -Path $working | Out-Null
    $identity = Join-Path $working 'ReleaseInfo.cs'
    "internal static class ReleaseInfo { public const string Id = `"$digest`"; }" |
        Set-Content -Encoding utf8 -LiteralPath $identity

    $framework = Join-Path $env:SystemRoot 'Microsoft.NET/Framework64/v4.0.30319'
    $compiler = Join-Path $framework 'csc.exe'
    $output = Join-Path (Get-Location).Path 'dist/BoloBhai-Portable-x64.exe'
    $icon = (Resolve-Path -LiteralPath 'assets/BoloBhai.ico').Path
    $source = (Resolve-Path -LiteralPath 'scripts/BoloBhaiPortable.cs').Path
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$output" "/win32icon:$icon" "/resource:$zip,BoloBhai.zip" /reference:System.Windows.Forms.dll "/reference:$framework/System.IO.Compression.dll" "/reference:$framework/System.IO.Compression.FileSystem.dll" $identity $source
    if ($LASTEXITCODE) { throw 'The portable launcher could not be compiled.' }
    Get-Item -LiteralPath $output | Select Name,Length
}
finally { Pop-Location }


