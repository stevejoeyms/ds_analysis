<#
.SYNOPSIS
  Download Windows x64 offline Python wheels on an internet-connected staging machine.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\download_offline_wheels.ps1
#>
param(
  [string]$PythonVersion = "3.12",
  [string]$OutDir = ".\assets\wheels-win64"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "[1/2] Downloading core wheels for Windows x64 (Python $PythonVersion)..."
python -m pip download -r .\requirements.txt `
  --dest $OutDir `
  --platform win_amd64 `
  --python-version $PythonVersion `
  --only-binary=:all:

Write-Host "[2/2] Downloading optional office/chart wheels..."
python -m pip download -r .\requirements-optional.txt `
  --dest $OutDir `
  --platform win_amd64 `
  --python-version $PythonVersion `
  --only-binary=:all:

Write-Host "Done. Offline wheels saved to $OutDir"
