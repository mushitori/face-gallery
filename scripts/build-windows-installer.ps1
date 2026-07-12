# Build Face Gallery Windows installer via Tauri (--no-bundle) + Inno Setup.
# Uses whichever sidecar is currently in src-tauri/binaries/ (CPU or CUDA).
#
# Usage (from repo root):
#   powershell -ExecutionPolicy Bypass -File scripts/build-windows-installer.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/build-windows-installer.ps1 -SkipAppBuild
#
# Requires: Inno Setup 6 (ISCC.exe). Install: winget install JRSoftware.InnoSetup
param(
  [switch]$SkipAppBuild
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path $PSScriptRoot -Parent
$SrcTauri = Join-Path $RepoRoot "src-tauri"
$Binaries = Join-Path $SrcTauri "binaries"
$ReleaseDir = Join-Path $SrcTauri "target\release"
$WindowsDir = Join-Path $SrcTauri "windows"
$StageDir = Join-Path $WindowsDir "stage"
$IssPath = Join-Path $WindowsDir "face-gallery.iss"
$OutDir = Join-Path $RepoRoot "dist\installer"

$SidecarExe = Join-Path $Binaries "api-x86_64-pc-windows-msvc.exe"
$SidecarInternal = Join-Path $Binaries "_internal"
$AppExeName = "face-gallery.exe"

function Find-ISCC {
  $candidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "${env:LocalAppData}\Programs\Inno Setup 6\ISCC.exe"
  )
  foreach ($p in $candidates) {
    if (Test-Path $p) { return $p }
  }
  $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}

function Get-AppVersion {
  $conf = Get-Content (Join-Path $SrcTauri "tauri.conf.json") -Raw | ConvertFrom-Json
  return [string]$conf.version
}

function Get-SidecarVariant {
  $cuda = Get-ChildItem $SidecarInternal -Recurse -Filter "onnxruntime_providers_cuda.dll" -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($cuda) { return "cuda" }
  return "cpu"
}

# --- Preconditions ---
if (-not (Test-Path $SidecarExe)) {
  throw "Missing sidecar exe: $SidecarExe`nBuild one first: pnpm build:api:cuda  OR  pnpm build:api:cpu"
}
if (-not (Test-Path $SidecarInternal)) {
  throw "Missing sidecar _internal: $SidecarInternal`nRebuild the API sidecar (onedir)."
}
if (-not (Test-Path $IssPath)) {
  throw "Missing Inno script: $IssPath"
}

$Iscc = Find-ISCC
if (-not $Iscc) {
  throw @"
Inno Setup 6 not found (ISCC.exe).
Install it with:
  winget install --id JRSoftware.InnoSetup -e
Then re-run this script.
"@
}

$Version = Get-AppVersion
$Variant = Get-SidecarVariant
Write-Host "Sidecar variant: $Variant"
Write-Host "App version:     $Version"
Write-Host "ISCC:            $Iscc"

# --- Build app (no MSI/NSIS) ---
if (-not $SkipAppBuild) {
  Write-Host "Running: pnpm exec tauri build --no-bundle"
  Push-Location $RepoRoot
  try {
    pnpm exec tauri build --no-bundle
    if ($LASTEXITCODE -ne 0) {
      throw "tauri build --no-bundle failed (exit $LASTEXITCODE)"
    }
  }
  finally {
    Pop-Location
  }
}
else {
  Write-Host "Skipping tauri build (-SkipAppBuild)"
}

$AppExe = Join-Path $ReleaseDir $AppExeName
if (-not (Test-Path $AppExe)) {
  throw "Missing $AppExe - run without -SkipAppBuild first"
}

# --- Stage payload (clean install layout) ---
Write-Host "Staging installer payload -> $StageDir"
if (Test-Path $StageDir) {
  Remove-Item $StageDir -Recurse -Force
}
New-Item -ItemType Directory -Path $StageDir -Force | Out-Null

Copy-Item $AppExe (Join-Path $StageDir $AppExeName) -Force
# Tauri sidecar("api") resolves to {appDir}/api.exe (triple suffix is only for binaries/ source).
Copy-Item $SidecarExe (Join-Path $StageDir "api.exe") -Force
Copy-Item $SidecarInternal (Join-Path $StageDir "_internal") -Recurse -Force

$StageBytes = (Get-ChildItem $StageDir -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("Staged payload: {0:N1} MB" -f ($StageBytes / 1MB))

# --- Compile Inno ---
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
Write-Host "Compiling Inno Setup installer (this can take a while for CUDA)..."
& $Iscc `
  "/DMyAppVersion=$Version" `
  "/DMyAppVariant=$Variant" `
  $IssPath
if ($LASTEXITCODE -ne 0) {
  throw "ISCC failed (exit $LASTEXITCODE)"
}

$Setup = Join-Path $OutDir "FaceGallery-$Version-x64-$Variant-setup.exe"
if (-not (Test-Path $Setup)) {
  throw "Expected installer not found: $Setup"
}

$SetupMb = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
Write-Host ""
Write-Host ("Installer ready: {0} ({1} MB)" -f $Setup, $SetupMb)
Write-Host "Install layout: face-gallery.exe + api.exe + _internal/"
