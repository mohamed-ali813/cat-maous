# Build Cat Maous for Windows.
#
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
#
# Produces dist\CatMaous\CatMaous.exe and dist\CatMaous-win64.zip.
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root

Write-Host "==> Python" -ForegroundColor Cyan
python --version

Write-Host "==> virtual environment" -ForegroundColor Cyan
if (-not (Test-Path ".venv-win")) {
    python -m venv .venv-win
}
$python = Join-Path $root ".venv-win\Scripts\python.exe"

& $python -m pip install --upgrade pip
& $python -m pip install "PyQt6>=6.4" "pyinstaller>=6.3"

Write-Host "==> icons" -ForegroundColor Cyan
& $python packaging\make_icons.py

Write-Host "==> PyInstaller" -ForegroundColor Cyan
& $python -m PyInstaller packaging\windows\cat-maous.spec --noconfirm --clean

Write-Host "==> zip" -ForegroundColor Cyan
if (Test-Path "dist\CatMaous-win64.zip") { Remove-Item "dist\CatMaous-win64.zip" }
Compress-Archive -Path "dist\CatMaous" -DestinationPath "dist\CatMaous-win64.zip"

Write-Host ""
Write-Host "Done: dist\CatMaous\CatMaous.exe" -ForegroundColor Green
Write-Host "Zip : dist\CatMaous-win64.zip" -ForegroundColor Green
