param([switch]$Background)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$web = Join-Path $root 'frontend'
$node = (Get-Command node.exe).Source
if (!(Test-Path -LiteralPath (Join-Path $web 'node_modules/vite/bin/vite.js'))) {
    throw 'Install frontend dependencies first.'
}
$options = @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort')
if (!$Background) {
    Push-Location $web
    try { & $node @options } finally { Pop-Location }
    return
}
if (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 5173 is already in use. The existing listener was left unchanged.'
}
$logs = Join-Path $root 'backend/data'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$previous = $env:CI
try {
    $env:CI = 'true'
    $process = Start-Process -FilePath $node -ArgumentList $options -WorkingDirectory $web -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs 'frontend.stdout.log') -RedirectStandardError (Join-Path $logs 'frontend.stderr.log')
} finally { $env:CI = $previous }
for ($i = 0; $i -lt 30; $i++) {
    if ($process.HasExited) { throw "Frontend exited. See $logs/frontend.stderr.log" }
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5173/login' -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            Write-Output "Frontend ready http://127.0.0.1:5173/login (PID $($process.Id))"
            return
        }
    } catch { Start-Sleep -Milliseconds 350 }
}
throw 'Frontend did not become ready in time.'
