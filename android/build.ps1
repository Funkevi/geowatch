# Builds the signed GeoWatch.apk, writing only to D:.   Usage:  .\build.ps1
$ErrorActionPreference = 'Continue'  # Gradle prints harmless warnings on stderr
Set-Location $PSScriptRoot
. .\devenv.ps1
.\gradlew.bat assembleRelease --console=plain --no-daemon   # leaves no background Java process running
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Copy-Item app\build\outputs\apk\release\app-release.apk ..\GeoWatch.apk -Force
Write-Host "Built $(Resolve-Path ..\GeoWatch.apk)"
