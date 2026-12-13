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
# Optional portable cache installed for this user. A cache outage must not block login.
if ($env:AF_LOCAL_CONTEXT_REDIS -eq '1' -and $env:LOCALAPPDATA) {
    try {
        $cacheRoot = Join-Path $env:LOCALAPPDATA 'AgentFlow\cache-redis'
        $server = Get-ChildItem -LiteralPath $cacheRoot -Filter 'redis-server.exe' -File -Recurse |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.DirectoryName 'agentflow.conf') } |
            Select-Object -First 1
        if ($server -and -not (Get-NetTCPConnection -LocalPort 6379 -State Listen -ErrorAction SilentlyContinue)) {
            if ((Get-FileHash -LiteralPath $server.FullName).Hash -ne $env:AF_LOCAL_REDIS_SHA256) {
                throw 'Unexpected Redis binary'
            }
            Start-Process -FilePath $server.FullName -ArgumentList 'agentflow.conf' -WorkingDirectory $server.DirectoryName -WindowStyle Hidden
        }
    } catch {
        Write-Warning 'Local Redis unavailable. Context reads will use the local cache and MySQL.'
    }
}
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
