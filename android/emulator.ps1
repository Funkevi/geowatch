# Starts the GeoWatchTest emulator stored on D:\AndroidAVD, writing only to D:.   Usage:  .\emulator.ps1
Set-Location $PSScriptRoot
. .\devenv.ps1
& "$env:ANDROID_HOME\emulator\emulator.exe" -avd GeoWatchTest -no-snapshot -no-boot-anim -no-audio
