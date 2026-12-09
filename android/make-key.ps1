# Creates the release signing key for the Android app (run once).   Usage:  .\make-key.ps1
#
# Writes geowatch-release.jks and keystore.properties (both git-ignored). Back them up and keep
# them private: every update of the installed app must be signed with this same key.
Set-Location $PSScriptRoot
. .\devenv.ps1
if (Test-Path keystore.properties) { Write-Host 'keystore.properties already exists; nothing to do.'; return }
$chars = [char[]]((48..57) + (65..90) + (97..122))
$pw = -join (1..24 | ForEach-Object { $chars | Get-Random })
& "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -keystore geowatch-release.jks -alias geowatch -keyalg RSA `
    -keysize 2048 -validity 10000 -storepass $pw -keypass $pw -dname 'CN=GeoWatch, O=GeoWatch'
if ($LASTEXITCODE -ne 0) { throw 'keytool failed' }
@("storeFile=geowatch-release.jks", "storePassword=$pw", "keyAlias=geowatch", "keyPassword=$pw") |
    Set-Content keystore.properties -Encoding ascii
Write-Host 'Created geowatch-release.jks and keystore.properties. Back both up somewhere safe.'
