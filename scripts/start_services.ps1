param(
    [string]$PythonExe = 'python'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root 'logs/services'
$stateFile = Join-Path $logDir 'processes.json'

function Test-LocalPort([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        return $client.ConnectAsync('127.0.0.1', $Port).Wait(200)
    } catch {
        return $false
    } finally {
        $client.Dispose()
    }
}

if (Test-Path -LiteralPath $stateFile) {
    throw 'Run scripts/stop_services.ps1 before starting another batch.'
}
$python = (Get-Command $PythonExe -CommandType Application).Source

# Read the same port settings as the Python servers.
Push-Location -LiteralPath $root
try {
    $portJson = & $python -B -c "import config, os, json; print(json.dumps([int(os.getenv('WEATHER_MCP_PORT', '8012')), int(os.getenv('TICKET_MCP_PORT', '8001')), int(os.getenv('TRIP_MCP_PORT', '8003'))]))"
    if ($LASTEXITCODE -ne 0) { throw 'Could not read MCP port settings.' }
    $ports = ConvertFrom-Json -InputObject $portJson
} finally {
    Pop-Location
}

$services = @(
    @{ Module = 'mcp_server.mcp_weather_server'; Port = $ports[0] }
    @{ Module = 'mcp_server.mcp_ticket_server';  Port = $ports[1] }
    @{ Module = 'mcp_server.mcp_trip_server';    Port = $ports[2] }
    @{ Module = 'a2a_server.weather_server';     Port = 5005 }
    @{ Module = 'a2a_server.ticket_server';      Port = 5006 }
    @{ Module = 'a2a_server.trip_server';        Port = 5007 }
    @{ Module = 'a2a_server.guide_server';       Port = 5008 }
)

$duplicates = $services | Group-Object -Property { $_.Port } | Where-Object Count -gt 1
if ($duplicates) { throw "Duplicate service port: $($duplicates.Name -join ', ')" }
foreach ($service in $services) {
    if (Test-LocalPort $service.Port) {
        throw "Port $($service.Port) is already in use. Stop its listener before starting this batch."
    }
}

New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$records = @()
try {
    foreach ($service in $services) {
        $module = $service.Module
        $stderrLog = Join-Path $logDir "$module.err.log"
        $process = Start-Process -FilePath $python -ArgumentList @('-B', '-X', 'utf8', '-u', '-m', $module) `
            -WorkingDirectory $root -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $logDir "$module.out.log") -RedirectStandardError $stderrLog

        $records += @{
            Module = $module
            Pid = $process.Id
            StartedAt = $process.StartTime.ToUniversalTime().Ticks.ToString()
        }
        ConvertTo-Json -InputObject $records | Set-Content -LiteralPath $stateFile -Encoding utf8

        $deadline = [DateTime]::UtcNow.AddSeconds(20)
        while (-not (Test-LocalPort $service.Port)) {
            if ($process.HasExited -or [DateTime]::UtcNow -ge $deadline) {
                throw "$module did not start on port $($service.Port). See $stderrLog"
            }
            Start-Sleep -Milliseconds 250
        }
        if ($process.HasExited) { throw "$module exited. See $stderrLog" }
        Write-Host "Started $module on $($service.Port) (PID $($process.Id))"
    }
} catch {
    if (Test-Path -LiteralPath $stateFile) {
        & (Join-Path $PSScriptRoot 'stop_services.ps1')
    }
    throw
}

Write-Host "All $($services.Count) services are listening. Logs: $logDir"
