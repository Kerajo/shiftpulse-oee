param([switch]$Detached)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'prepare-demo.ps1')
$project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $project
try {
    $arguments = @('compose', 'up', '--build')
    if ($Detached) { $arguments += '--detach' }
    & docker @arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose exited with code $LASTEXITCODE." }
} finally { Pop-Location }
