<# Stop the IFBeam MCP server started by start-ifbeam-mcp.ps1. #>
param([switch]$Force)
$pidfile = Join-Path $PSScriptRoot "run\ifbeam-mcp.pid"
if (-not (Test-Path $pidfile)) { Write-Host "ifbeam-mcp is not running"; exit 0 }
$procId = [int](Get-Content $pidfile)
$p = Get-Process -Id $procId -ErrorAction SilentlyContinue
if ($p) {
    if ($Force) { Stop-Process -Id $procId -Force } else {
        Stop-Process -Id $procId
        if (-not $p.WaitForExit(10000)) { Stop-Process -Id $procId -Force }
    }
}
Remove-Item -Force $pidfile -ErrorAction SilentlyContinue
Write-Host "ifbeam-mcp stopped (pid $procId)"
