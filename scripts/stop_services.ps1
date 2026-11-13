$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $root 'logs/services/processes.json'

if (-not (Test-Path -LiteralPath $stateFile)) {
    Write-Host 'No batch-started services to stop.'
    return
}

$saved = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
# PowerShell 5.1 emits a JSON array as one object. Normalize after assignment.
$records = @($saved)
[array]::Reverse($records)
$remaining = @()

foreach ($record in $records) {
    try {
        $process = Get-Process -Id $record.Pid -ErrorAction SilentlyContinue
        if (-not $process -or $process.HasExited) { continue }
        # Windows can reuse a PID. Also check the recorded start time.
        if ($process.StartTime.ToUniversalTime().Ticks.ToString() -ne $record.StartedAt) {
            throw 'Process start time does not match the saved record.'
        }

        Stop-Process -InputObject $process -ErrorAction Stop
        if (-not $process.WaitForExit(5000)) { throw 'Process did not exit.' }
        Write-Host "Stopped $($record.Module) (PID $($record.Pid))"
    } catch {
        $remaining += $record
        Write-Warning "Could not stop $($record.Module) (PID $($record.Pid)): $_"
    }
}

if ($remaining.Count -eq 0) {
    Remove-Item -LiteralPath $stateFile
    Write-Host 'All batch-started services are stopped.'
} else {
    ConvertTo-Json -InputObject $remaining | Set-Content -LiteralPath $stateFile -Encoding utf8
    throw 'Some services are still running; their process records were kept.'
}
