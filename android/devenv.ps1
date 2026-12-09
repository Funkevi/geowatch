# Environment for the Android tools. Dot-source it before running Gradle, adb or the emulator:
#     . .\devenv.ps1
#
# Any variable you have already set is kept. Otherwise it uses the default locations below,
# which keep all build files on the D: drive. Edit them to suit your PC.
param()

function Set-Default($name, $value) {
    if (-not [Environment]::GetEnvironmentVariable($name, 'Process')) { Set-Item "env:$name" $value }
}

$cache = if ($env:GEOWATCH_DEV_CACHE) { $env:GEOWATCH_DEV_CACHE } else { 'D:\DevCache' }

Set-Default JAVA_HOME          'D:\Android Studio\jbr'          # JDK 17+ (Android Studio ships one)
Set-Default ANDROID_HOME       'D:\Android\Sdk'                 # Android SDK
Set-Default ANDROID_SDK_ROOT   $env:ANDROID_HOME
Set-Default GRADLE_USER_HOME   'D:\Gradle'                      # Gradle downloads and caches
Set-Default ANDROID_USER_HOME  'D:\Android\.android'            # adb keys, emulator settings
Set-Default ANDROID_AVD_HOME   'D:\AndroidAVD'                  # emulators used for testing
Set-Default ANDROID_EMULATOR_HOME $env:ANDROID_USER_HOME

New-Item -ItemType Directory -Force "$cache\temp" | Out-Null
$env:TEMP = "$cache\temp"; $env:TMP = "$cache\temp"            # keep temporary files off C:

if (-not (Test-Path "$env:JAVA_HOME\bin\java.exe")) { Write-Warning "JAVA_HOME not found: $env:JAVA_HOME" }
if (-not (Test-Path $env:ANDROID_HOME)) { Write-Warning "Android SDK not found: $env:ANDROID_HOME" }

# Gradle reads the SDK location from local.properties; create it if missing.
$lp = Join-Path $PSScriptRoot 'local.properties'
if (-not (Test-Path $lp)) { "sdk.dir=$($env:ANDROID_HOME -replace '\\', '/')" | Set-Content $lp -Encoding ascii }
