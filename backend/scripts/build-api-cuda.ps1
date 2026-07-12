# Build FastAPI sidecar for Tauri (Windows x64) with CUDA 12 + cuDNN 9 bundled.
# Outputs a PyInstaller onedir layout shared with the CPU build:
#   src-tauri/binaries/api-x86_64-pc-windows-msvc.exe
#   src-tauri/binaries/_internal/
# Running this replaces any previous CPU/CUDA sidecar in that folder.
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
$RepoRoot = Split-Path $Root -Parent
$OutDir = Join-Path $RepoRoot "src-tauri\binaries"
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

Set-Location $Root
uv sync

$Entry = Join-Path $Root "src\face_gallery\main.py"
$Schema = Join-Path $Root "src\face_gallery\db\schema.sql"
$InsightfaceObjects = Join-Path $Root ".venv\Lib\site-packages\insightface\data\objects"
$SitePackages = Join-Path $Root ".venv\Lib\site-packages"
$NvidiaRoot = Join-Path $SitePackages "nvidia"
$BuildDir = Join-Path $Root "build\pyinstaller"
$DistDir = Join-Path $Root "dist"

if (-not (Test-Path $Schema)) {
  throw "Database schema not found: $Schema"
}
if (-not (Test-Path $InsightfaceObjects)) {
  throw "InsightFace data not found: $InsightfaceObjects (run uv sync first)"
}
if (-not (Test-Path $NvidiaRoot)) {
  throw "NVIDIA pip packages not found at $NvidiaRoot (uv sync onnxruntime-gpu[cuda,cudnn])"
}

# Critical DLLs that must exist in the venv before we can ship CUDA acceleration.
$RequiredDllPatterns = @(
  "cudnn\bin\cudnn64_9.dll",
  "cudnn\bin\cudnn_engines_tensor_ir64_9.dll",
  "cudnn\bin\cudnn_engines_precompiled64_9.dll",
  "cudnn\bin\cudnn_engines_runtime_compiled64_9.dll",
  "cublas\bin\cublas64_12.dll",
  "cublas\bin\cublasLt64_12.dll",
  "cuda_runtime\bin\cudart64_12.dll"
)
foreach ($rel in $RequiredDllPatterns) {
  $path = Join-Path $NvidiaRoot $rel
  if (-not (Test-Path $path)) {
    throw "Required CUDA DLL missing: $path"
  }
}

$OrtCuda = Get-ChildItem (Join-Path $SitePackages "onnxruntime\capi") -Filter "onnxruntime_providers_cuda.dll" -ErrorAction SilentlyContinue
if (-not $OrtCuda) {
  throw "onnxruntime_providers_cuda.dll not found under onnxruntime/capi (is onnxruntime-gpu installed?)"
}

# Explicitly bundle every nvidia/*/bin DLL so PyInstaller keeps nvidia/<pkg>/bin layout
# (required by face_gallery.ml.nvidia_dll_path at runtime). Namespace --collect-all nvidia
# alone is unreliable for these wheels.
# onedir (default): small api.exe + _internal/ — required for MSI (<2GiB per file).
$PyArgs = @(
  "--noconfirm",
  "--clean",
  "--noupx",
  "--name", "api",
  "--distpath", $DistDir,
  "--workpath", $BuildDir,
  "--paths", (Join-Path $Root "src"),
  "--add-data", "${Schema};face_gallery/db",
  "--add-data", "${InsightfaceObjects};objects",
  "--hidden-import=face_gallery",
  "--hidden-import=face_gallery.main",
  "--hidden-import=face_gallery.config",
  "--hidden-import=face_gallery.ml.model_setup",
  "--hidden-import=face_gallery.ml.insightface_app",
  "--hidden-import=face_gallery.ml.nvidia_dll_path",
  "--hidden-import=uvicorn.logging",
  "--hidden-import=uvicorn.loops",
  "--hidden-import=uvicorn.loops.auto",
  "--hidden-import=uvicorn.protocols",
  "--hidden-import=uvicorn.protocols.http",
  "--hidden-import=uvicorn.protocols.http.auto",
  "--hidden-import=uvicorn.protocols.websockets",
  "--hidden-import=uvicorn.protocols.websockets.auto",
  "--hidden-import=uvicorn.lifespan",
  "--hidden-import=uvicorn.lifespan.on",
  "--collect-all", "insightface",
  "--collect-all", "onnxruntime"
)

$DllCount = 0
Get-ChildItem $NvidiaRoot -Directory | ForEach-Object {
  $pkg = $_.Name
  $binDir = Join-Path $_.FullName "bin"
  if (-not (Test-Path $binDir)) { return }
  Get-ChildItem $binDir -File | ForEach-Object {
    $dest = "nvidia/$pkg/bin"
    $PyArgs += "--add-binary"
    $PyArgs += "$($_.FullName);$dest"
    $DllCount++
  }
}
Write-Host "Bundling $DllCount NVIDIA DLL/file(s) from $NvidiaRoot"
if ($DllCount -lt 1) {
  throw "No NVIDIA bin files found to bundle"
}

$PyArgs += $Entry

Write-Host "Running PyInstaller CUDA onedir build (this can take several minutes; CUDA libs are large)..."
uv run pyinstaller @PyArgs

$SourceDir = Join-Path $DistDir "api"
$SourceExe = Join-Path $SourceDir "api.exe"
$SourceInternal = Join-Path $SourceDir "_internal"
if (-not (Test-Path $SourceExe)) {
  throw "PyInstaller output not found: $SourceExe"
}
if (-not (Test-Path $SourceInternal)) {
  throw "PyInstaller _internal not found: $SourceInternal"
}

# Verify onedir tree contains CUDA/cuDNN engine libs.
$VerifyScript = @'
import sys
from pathlib import Path

root = Path(sys.argv[1])
required = [
    "cudnn_engines_tensor_ir64_9.dll",
    "cudnn64_9.dll",
    "cublasLt64_12.dll",
    "cublas64_12.dll",
    "cudart64_12.dll",
    "onnxruntime_providers_cuda.dll",
]
names = [p.name.lower() for p in root.rglob("*") if p.is_file()]
print(f"Bundle files: {len(names)}")
missing = []
for r in required:
    hits = [n for n in names if r.lower() in n]
    print(("OK  " if hits else "MISS") + f" {r}" + (f" -> {hits[0]}" if hits else ""))
    if not hits:
        missing.append(r)
if missing:
    raise SystemExit("Missing required CUDA libs in sidecar: " + ", ".join(missing))
print("CUDA library bundle verification passed")
'@

$VerifyPath = Join-Path $BuildDir "verify_cuda_bundle.py"
New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
Set-Content -Path $VerifyPath -Value $VerifyScript -Encoding UTF8
uv run python $VerifyPath $SourceInternal
if ($LASTEXITCODE -ne 0) {
  throw "CUDA bundle verification failed"
}

$TargetName = "api-x86_64-pc-windows-msvc.exe"
$DestExe = Join-Path $OutDir $TargetName
$DestInternal = Join-Path $OutDir "_internal"

# Replace any previous CPU/CUDA sidecar so only one variant is present for Tauri.
if (Test-Path $DestExe) { Remove-Item $DestExe -Force }
if (Test-Path $DestInternal) { Remove-Item $DestInternal -Recurse -Force }

Copy-Item $SourceExe $DestExe -Force
Copy-Item $SourceInternal $DestInternal -Recurse -Force

$ExeMb = [math]::Round((Get-Item $DestExe).Length / 1MB, 1)
$InternalBytes = (Get-ChildItem $DestInternal -Recurse -File | Measure-Object Length -Sum).Sum
$InternalMb = [math]::Round($InternalBytes / 1MB, 1)
Write-Host "CUDA sidecar installed (onedir):"
Write-Host "  $DestExe ($ExeMb MB)"
Write-Host "  $DestInternal ($InternalMb MB)"
Write-Host ""
Write-Host "Rebuild the installer from repo root: pnpm tauri:build"
Write-Host "Smoke CUDA path (optional): .\dist\api\api.exe --test-detect <image.jpg>"
