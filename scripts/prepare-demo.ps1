$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$secrets = Join-Path $project '.secrets'
[void][System.IO.Directory]::CreateDirectory($secrets)
if ($IsLinux -or $IsMacOS) { & chmod 700 $secrets }

foreach ($name in @('db-admin-password', 'db-app-password', 'db-migrate-password', 'replay-token')) {
    $path = Join-Path $secrets $name
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        if ($IsLinux -or $IsMacOS) { & chmod 644 $path }
        continue
    }
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $value = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    $handle = [System.IO.File]::Open($path, 'CreateNew', 'Write', 'None')
    try {
        $encoded = [System.Text.Encoding]::ASCII.GetBytes($value + "`n")
        $handle.Write($encoded, 0, $encoded.Length)
    } finally { $handle.Dispose() }
    if ($IsLinux -or $IsMacOS) { & chmod 644 $path }
}

# Compose mounts this file even when the team runs the demo without a model key.
$openaiKeyPath = Join-Path $secrets 'openai-api-key'
if (-not (Test-Path -LiteralPath $openaiKeyPath -PathType Leaf)) {
    try {
        [System.IO.File]::Open($openaiKeyPath, 'CreateNew', 'Write', 'None').Dispose()
    } catch [System.IO.IOException] {
        if (-not (Test-Path -LiteralPath $openaiKeyPath -PathType Leaf)) { throw }
    }
}
if ($IsLinux -or $IsMacOS) { & chmod 644 $openaiKeyPath }
