# Build a single-file EXE with embedded FFmpeg.
# Usage: powershell -ExecutionPolicy Bypass -File .\build.ps1
param(
    [string]$Ffmpeg = 'F:\DSH WorkPlace\.tools\ffmpeg\bin\ffmpeg.exe',
    [string]$Name = 'MediaConvert'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Test-Path $Ffmpeg)) {
    throw "FFmpeg not found: $Ffmpeg (pass -Ffmpeg to override)"
}
$sizeMB = [math]::Round((Get-Item $Ffmpeg).Length / 1MB, 1)
Write-Host "FFmpeg: $Ffmpeg ($sizeMB MB)"

$icon = Join-Path $root 'assets\app.ico'
if (-not (Test-Path $icon)) {
    throw "Icon not found: $icon (run tools\make_icon.ps1 and tools\make_ico.py first)"
}

Remove-Item build, dist -Recurse -Force -ErrorAction SilentlyContinue

python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name $Name `
    --icon $icon `
    --add-binary "$Ffmpeg;." `
    --add-data "$icon;assets" `
    --exclude-module PIL `
    --exclude-module numpy `
    --exclude-module pyinstaller `
    run.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$exe = Join-Path $root "dist\$Name.exe"
$exeMB = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host ""
Write-Host "Build OK: $exe ($exeMB MB)"
