<#
.SYNOPSIS
  Create .\venv, install or update dependencies, optionally build the C++ library, run tests.
.EXAMPLE
  .\bootstrap.ps1 -Cpp
#>
param([switch]$Cpp, [switch]$NoTest, [string]$Python = "py")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$venv = Join-Path $PSScriptRoot "venv"
if (-not (Test-Path $venv)) {
    Write-Host "creating venv in $venv"
    if ($Python -eq "py") { & py -3 -m venv $venv } else { & $Python -m venv $venv }
}
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet --upgrade -r requirements-dev.txt
& $vpy -m pip install --quiet --upgrade -e .
$sso = Join-Path $PSScriptRoot "..\Fermi-SSO-AccessLib\setup.py"
if (Test-Path $sso) {
    & $vpy -m pip install --quiet -e (Split-Path $sso)
} else {
    & $vpy -m pip install --quiet "requests-fermi_sso @ git+ssh://git@github.com/normanajn/Fermilab-SSO-AccessLib.git"
    if ($LASTEXITCODE -ne 0) { Write-Warning "SSO library not installed; catalogue commands unavailable" }
}
if ($Cpp) { & (Join-Path $PSScriptRoot "scripts\build-cpp.ps1") }
if (-not $NoTest) { & $vpy -m pytest -q }
Write-Host "done. Try: $venv\Scripts\ifbeam.exe var E:TOR101 -e e,a9"
