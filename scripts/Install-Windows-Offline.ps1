<#
.SYNOPSIS
  Offline installation script for Windows Enterprise Intranet (DSH + Python wheels + Skills).
  Avoids spaces in DSH offline plugin path and disables pnpm 24h minimumReleaseAge check.
#>
param(
  [string]$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path,
  [string]$WheelsDir = (Join-Path (Resolve-Path "$PSScriptRoot\..").Path "assets\wheels-win64"),
  [string]$DshHome = "$env:USERPROFILE\.dsh"
)

$ErrorActionPreference = "Stop"

if ($ProjectRoot -match "\s") {
  Write-Warning "ProjectRoot contains spaces ($ProjectRoot). DSH 'plugin add' on Windows may fail on paths with spaces; prefer e.g. C:\dsh-data-expert."
}

Write-Host "[1/3] Checking Python..."
python --version

if (Test-Path $WheelsDir) {
  Write-Host "[2/3] Installing Python dependencies strictly offline from $WheelsDir ..."
  python -m pip install --no-index --find-links="$WheelsDir" -r (Join-Path $ProjectRoot "requirements.txt")
  if (Test-Path (Join-Path $ProjectRoot "requirements-optional.txt")) {
    python -m pip install --no-index --find-links="$WheelsDir" -r (Join-Path $ProjectRoot "requirements-optional.txt")
  }
} else {
  Write-Host "[2/3] No offline wheels folder found at $WheelsDir; verifying pre-installed Python packages..."
  python -c "import pandas, numpy, openpyxl, yaml; print('Core Python dependencies OK')"
}

Write-Host "[3/3] Installing DSH Skills and configuring pnpm offline workspace..."
$SkillsTarget = Join-Path $DshHome "skills"
New-Item -ItemType Directory -Force -Path $SkillsTarget | Out-Null
Copy-Item -Recurse -Force (Join-Path $ProjectRoot ".dsh\skills\*") $SkillsTarget

$PnpmWs = Join-Path $ProjectRoot "pnpm-workspace.yaml"
if (-not (Test-Path $PnpmWs)) {
  Set-Content -Path $PnpmWs -Value "minimumReleaseAge: 0`n" -Encoding UTF8
}

Write-Host "Installation complete. Skills synced to $SkillsTarget."
Write-Host "Next: verify with 'python -m ba_da_engine.cli list-ops' and link ds_playwright landing dir to workspace/landing/web."
