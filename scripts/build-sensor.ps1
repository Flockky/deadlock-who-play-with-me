param(
    [string]$BridgeUrl = "https://127.0.0.1:27342/bridge"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $root "build\sensor-stage"
$dist = Join-Path $root "dist"
$vpk = Join-Path $dist "WhoSensor.vpk"
$zip = Join-Path $dist "WhoSensor.zip"

if ($BridgeUrl -notmatch '^https://127\.0\.0\.1:[0-9]+/bridge$') {
    throw "BridgeUrl must look like https://127.0.0.1:<port>/bridge (Deadlock's HTML panel loads only https URLs; the port must match the app's HTTPS bridge)"
}

$modlock = $null
foreach ($candidate in @(
    $env:MODLOCK,
    (Join-Path $root "tools\modlock.exe"),
    (Join-Path $root "tools\modlock")
)) {
    if ($candidate -and (Test-Path -LiteralPath $candidate)) {
        $modlock = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}
if (-not $modlock) {
    $cmd = Get-Command modlock -ErrorAction SilentlyContinue
    if ($cmd) { $modlock = $cmd.Source }
}
if (-not $modlock) {
    throw "modlock not found. Put modlock.exe in tools\ or add modlock to PATH. See https://github.com/paralin/modlock/releases"
}

if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item -Path (Join-Path $root "sensor\*") -Destination $stage -Recurse

$script = Join-Path $stage "panorama\scripts\who\who_sensor.js"
$text = [IO.File]::ReadAllText($script)
if ($text -notmatch '__WHO_BRIDGE_URL__') { throw "who_sensor.js does not contain __WHO_BRIDGE_URL__" }
$text = $text.Replace('__WHO_BRIDGE_URL__', $BridgeUrl)
[IO.File]::WriteAllText($script, $text, (New-Object System.Text.UTF8Encoding($false)))

New-Item -ItemType Directory -Force -Path $dist | Out-Null
if (Test-Path -LiteralPath $vpk) { Remove-Item -LiteralPath $vpk -Force }

& $modlock panorama compile $stage -o $vpk --addon who
if ($LASTEXITCODE -ne 0) { throw "VPK build failed" }

$readme = Join-Path $root "packaging\SENSOR_README.txt"
if (Test-Path -LiteralPath $readme) {
    Copy-Item -LiteralPath $readme -Destination (Join-Path $dist "README.txt") -Force
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
    Compress-Archive -Path $vpk, (Join-Path $dist "README.txt") -DestinationPath $zip -Force
}

Write-Host ""
Write-Host "Built:  $vpk"
if (Test-Path -LiteralPath $zip) { Write-Host "Pack:   $zip" }
Write-Host "Bridge: $BridgeUrl"
