param([switch]$Detached, [switch]$SkipKeyPrompt)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'prepare-demo.ps1')
$project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $project
try {
    $keyPath = Join-Path $project '.secrets/openai-api-key'
    if (-not $SkipKeyPrompt -and -not $env:CI -and -not [Console]::IsInputRedirected -and
        [Environment]::UserInteractive -and (Get-Item -LiteralPath $keyPath).Length -eq 0) {
        $secret = Read-Host 'Вставьте ключ OpenAI для разбора остановок или нажмите Enter для запуска без ИИ' -AsSecureString
        try {
            if ($secret.Length -gt 0) {
                $key = [System.Net.NetworkCredential]::new('', $secret).Password.Trim()
                [System.IO.File]::WriteAllText($keyPath, $key, [System.Text.UTF8Encoding]::new($false))
            }
        } finally {
            Remove-Variable key -ErrorAction SilentlyContinue
            $secret.Dispose()
        }
    }
    $arguments = @('compose', 'up', '--build')
    if ($Detached) { $arguments += '--detach' }
    & docker @arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose exited with code $LASTEXITCODE." }
} finally { Pop-Location }
