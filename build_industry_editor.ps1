# Build dist\Run8IndustryEditor-<version>.zip. Run from anywhere, on Windows.
param([string]$Version = '0.1.5')

Set-Location -Path $PSScriptRoot
function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

$py = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

& $py -m PyInstaller run8industryeditor.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { Fail 'PyInstaller build failed (is it installed in the venv?).' }

$app = Join-Path $PSScriptRoot 'dist\Run8IndustryEditor'
Copy-Item 'packaging\industry-editor\*' $app -Force
Copy-Item 'LICENSE' (Join-Path $app 'LICENSE.txt') -Force

foreach ($set in @(@('Edit SoCal', 'config-socal.ini'), @('Edit Southeast', 'config-southeast.ini'))) {
    $lines = '@echo off', 'cd /d "%~dp0"', "Run8IndustryEditor.exe $($set[1])", 'pause'
    Set-Content -Path (Join-Path $app "$($set[0]).bat") -Value $lines -Encoding ascii
}

$zip = "dist\Run8IndustryEditor-$Version.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $app -DestinationPath $zip
if (-not (Test-Path $zip)) { Fail 'Zip was not created.' }
Write-Host "Package: $((Resolve-Path $zip).Path)" -ForegroundColor Green
