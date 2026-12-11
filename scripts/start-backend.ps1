param([switch]$Background)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot 'backend'
$configFile = Join-Path $backendRoot '.env'
if (-not (Test-Path -LiteralPath $configFile)) { throw "Missing local configuration: $configFile" }
foreach ($line in Get-Content -LiteralPath $configFile -Encoding UTF8) {
    $entry = $line.Trim()
    if (-not $entry -or $entry.StartsWith('#')) { continue }
    $parts = $entry.Split('=', 2)
    if ($parts.Count -ne 2 -or $parts[0] -notmatch '^[A-Z][A-Z0-9_]*$') { throw 'Invalid local configuration entry' }
    [Environment]::SetEnvironmentVariable($parts[0], $parts[1], 'Process')
}
if (-not $env:DATABASE_URL) { throw 'DATABASE_URL is required' }
$pythonPath = Join-Path $backendRoot '.venv\Scripts\python.exe'
if ($Background) {
    $logRoot = Join-Path $backendRoot 'data'
    New-Item -ItemType Directory -Force -Path $logRoot | Out-Null
    $process = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'main:app', '--host', $env:HOST, '--port', $env:PORT) -WorkingDirectory $backendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logRoot 'backend.stdout.log') -RedirectStandardError (Join-Path $logRoot 'backend.stderr.log')
    Write-Output "Backend launched: PID $($process.Id)"
} else {
    Push-Location $backendRoot
    try { & $pythonPath -m uvicorn main:app --host $env:HOST --port $env:PORT }
    finally { Pop-Location }
}
