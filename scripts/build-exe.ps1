param(
    [switch]$NoClean
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = "python"
if (Test-Path -LiteralPath (Join-Path $root ".venv\Scripts\python.exe")) {
    $py = Join-Path $root ".venv\Scripts\python.exe"
}

& $py -m PyInstaller --version > $null 2> $null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller not found. Install dev dependencies first: $py -m pip install -r requirements-dev.txt"
}

$sensor = Join-Path $root "dist\WhoSensor.vpk"
if (-not (Test-Path -LiteralPath $sensor)) {
    throw "dist\WhoSensor.vpk not found. Build the sensor first: powershell -ExecutionPolicy Bypass -File scripts\build-sensor.ps1"
}

$icon = Join-Path $root "packaging\app.ico"
$arguments = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--onefile",
    "--windowed",
    "--name", "DeadlockTeammates",
    "--paths", $root,
    "--add-data", ($sensor + ";assets"),
    "--add-data", ((Join-Path $root "app\resources\bridge.html") + ";app\resources"),
    "--collect-submodules", "app",
    "--exclude-module", "PySide6.QtNetwork",
    "--exclude-module", "PySide6.QtQml",
    "--exclude-module", "PySide6.QtQuick",
    "--exclude-module", "PySide6.QtQuickWidgets",
    "--exclude-module", "PySide6.QtWebEngineCore",
    "--exclude-module", "PySide6.QtWebEngineWidgets",
    "--exclude-module", "PySide6.QtWebEngineQuick",
    "--exclude-module", "PySide6.QtMultimedia",
    "--exclude-module", "PySide6.QtPdf",
    "--exclude-module", "tkinter",
    "--distpath", (Join-Path $root "dist"),
    "--workpath", (Join-Path $root "build\pyinstaller"),
    "--specpath", (Join-Path $root "build\pyinstaller"),
    (Join-Path $root "packaging\launcher.py")
)
if (Test-Path -LiteralPath $icon) {
    $arguments = $arguments[0..2] + @("--icon", $icon) + $arguments[3..($arguments.Length - 1)]
}
if (-not $NoClean) {
    $arguments = $arguments[0..2] + @("--clean") + $arguments[3..($arguments.Length - 1)]
}

$oldPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $py @arguments
$buildCode = $LASTEXITCODE
$ErrorActionPreference = $oldPreference
if ($buildCode -ne 0) {
    throw "PyInstaller build failed (exit code $buildCode)"
}

$exe = Join-Path $root "dist\DeadlockTeammates.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "PyInstaller did not produce $exe"
}
$item = Get-Item -LiteralPath $exe
$hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
Write-Host ""
Write-Host ("Built:  {0} ({1:N1} MB)" -f $item.FullName, ($item.Length / 1MB))
Write-Host ("SHA256: {0}" -f $hash)
Write-Host "Copy this single file to another PC and run it - Python and pip are not needed there."
