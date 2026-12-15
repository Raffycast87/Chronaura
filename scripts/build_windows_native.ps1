[CmdletBinding()]
param(
    [string]$BuildDir = "build/windows",
    [ValidateSet("Debug", "Release", "RelWithDebInfo")]
    [string]$Configuration = "Release",
    [switch]$ProbeOnly,
    [string]$Generator = "Visual Studio 17 2022",
    [string]$VcpkgToolchain = $(if ($env:VCPKG_ROOT) { $env:VCPKG_ROOT } else { $env:VCPKG_INSTALLATION_ROOT })
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    throw "Questo script deve essere eseguito su Windows nativo. Non e' un cross-build Linux."
}
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) { throw "CMake non trovato nel PATH." }

$BuildPath = if ([System.IO.Path]::IsPathRooted($BuildDir)) { $BuildDir } else { Join-Path $Root $BuildDir }
$BuildPath = [System.IO.Path]::GetFullPath($BuildPath)
$CmakeArgs = @(
    "-S", $Root, "-B", $BuildPath,
    "-G", $Generator, "-A", "x64",
    "-DCHRONAURA_BUILD_OFFLINE_TESTS=ON",
    "-DCHRONAURA_BUILD_ALSA_ENGINE=OFF",
    "-DCHRONAURA_BUILD_WASAPI_BACKEND=ON"
)
if ($ProbeOnly) {
    $CmakeArgs += "-DCHRONAURA_BUILD_WINDOWS_ENGINE=OFF"
} else {
    $CmakeArgs += "-DCHRONAURA_BUILD_WINDOWS_ENGINE=ON"
}
if ($VcpkgToolchain) {
    $ToolchainFile = Join-Path $VcpkgToolchain "scripts/buildsystems/vcpkg.cmake"
    if (-not (Test-Path $ToolchainFile)) { throw "Toolchain vcpkg non trovato: $ToolchainFile" }
    $CmakeArgs += "-DCMAKE_TOOLCHAIN_FILE=$ToolchainFile"
    $CmakeArgs += "-DVCPKG_TARGET_TRIPLET=x64-windows"
}

Write-Host "[INFO] Root: $Root"
Write-Host "[INFO] Build: $BuildPath"
Write-Host "[INFO] Configuration: $Configuration"
if (-not $ProbeOnly -and -not $VcpkgToolchain) {
    Write-Warning "Windows Engine richiede OpenSSL Crypto x64; assicurati che CMake possa trovarlo."
}

& cmake @CmakeArgs
if ($LASTEXITCODE -ne 0) { throw "CMake configure fallito ($LASTEXITCODE)." }
$Targets = if ($ProbeOnly) { @("chronaura_wasapi_probe") } else { @("chronaura_wasapi_probe", "chronaura_engine_windows") }
& cmake --build $BuildPath --config $Configuration --parallel --target @Targets
if ($LASTEXITCODE -ne 0) { throw "Build Windows fallita ($LASTEXITCODE)." }
& ctest --test-dir $BuildPath -C $Configuration --output-on-failure
if ($LASTEXITCODE -ne 0) { throw "CTest Windows fallito ($LASTEXITCODE)." }

$Probe = Join-Path $BuildPath "$Configuration/chronaura_wasapi_probe.exe"
if (-not (Test-Path $Probe)) {
    $Probe = Join-Path $BuildPath "chronaura_wasapi_probe.exe"
}
if (Test-Path $Probe) {
    Write-Host "[PASS] Probe disponibile: $Probe"
    Write-Host "[INFO] Enumerazione read-only (non apre stream):"
    & $Probe --json
    if ($LASTEXITCODE -ne 0) { throw "Probe MMDevice fallito ($LASTEXITCODE)." }
}
Write-Host "[PASS] Build/probe WASAPI completati. Questo NON qualifica ancora il flusso audio fisico." 
