# Configure, build and test the C/C++ part of Fermi-IFBeam-AccessLib on Windows 11.
#   .\scripts\build-cpp.ps1 [-Live] [-Debug] [-NoPython] [-Prefix C:\ifbeam] [-Install] [-VcpkgRoot C:\vcpkg]
# Dependencies via vcpkg:  vcpkg install curl cppunit pybind11 --triplet x64-windows
param([switch]$Live, [switch]$Debug, [switch]$NoPython, [string]$Prefix = "", [switch]$Install,
      [string]$VcpkgRoot = $env:VCPKG_ROOT)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$type = if ($Debug) { "Debug" } else { "Release" }
$py = if ($NoPython) { "OFF" } else { "ON" }
$args = @("-S", ".", "-B", "build", "-DIFBEAM_BUILD_PYTHON=$py")
if ($VcpkgRoot) { $args += "-DCMAKE_TOOLCHAIN_FILE=$VcpkgRoot\scripts\buildsystems\vcpkg.cmake" }
if (Test-Path "venv\Scripts\python.exe") { $args += "-DPython_EXECUTABLE=$PWD\venv\Scripts\python.exe" }
if ($Prefix) { $args += "-DCMAKE_INSTALL_PREFIX=$Prefix" }
cmake @args
if ($LASTEXITCODE) { exit $LASTEXITCODE }
cmake --build build --config $type --parallel
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Push-Location build
if ($Live) { $env:IFBEAM_LIVE = "1" }
ctest -C $type --output-on-failure
$rc = $LASTEXITCODE
Pop-Location
if ($rc) { exit $rc }
if ($Install) { cmake --install build --config $type }
Write-Host "build OK"
