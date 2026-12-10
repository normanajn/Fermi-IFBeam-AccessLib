<# Start the IFBeam MCP server (streamable HTTP) in the background. #>
param([int]$Port = $(if ($env:IFBEAM_MCP_PORT) { [int]$env:IFBEAM_MCP_PORT } else { 8765 }),
      [string]$BindHost = "127.0.0.1", [switch]$NoBootstrap)
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force run | Out-Null
$pidfile = Join-Path $PSScriptRoot "run\ifbeam-mcp.pid"
if (-not $NoBootstrap) { & .\bootstrap.ps1 -NoTest | Out-Null }
$exe = Join-Path $PSScriptRoot "venv\Scripts\ifbeam-mcp.exe"
$p = Start-Process -FilePath $exe -PassThru -WindowStyle Hidden `
     -ArgumentList "--transport streamable-http --host $BindHost --port $Port --pid-file `"$pidfile`"" `
     -RedirectStandardError (Join-Path $PSScriptRoot "run\ifbeam-mcp.log")
Start-Sleep 2
Write-Host "ifbeam-mcp running: http://${BindHost}:$Port/mcp (pid $($p.Id))"
