# Build FastAPI sidecar (CPU-oriented) from the same CUDA-capable venv.
# Skips NVIDIA CUDA/cuDNN wheels and strips ORT CUDA/TensorRT provider DLLs.
# Runtime falls back to CPUExecutionProvider when CUDA is unavailable.
#
# Outputs the same PyInstaller onedir layout as the CUDA build (replaces it):
#   src-tauri/binaries/api-x86_64-pc-windows-msvc.exe
#   src-tauri/binaries/_internal/
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
$RepoRoot = Split-Path $Root -Parent
$OutDir = Join-Path $RepoRoot "src-tauri\binaries"
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

Set-Location $Root
if (-not (Test-Path (Join-Path $Root ".venv"))) {
  uv sync
}

$Entry = Join-Path $Root "src\face_gallery\main.py"
$Schema = Join-Path $Root "src\face_gallery\db\schema.sql"
$InsightfaceObjects = Join-Path $Root ".venv\Lib\site-packages\insightface\data\objects"
$SitePackages = Join-Path $Root ".venv\Lib\site-packages"
$BuildDir = Join-Path $Root "build\pyinstaller-cpu"
$DistDir = Join-Path $Root "dist"
$SpecPath = Join-Path $Root "api-cpu.spec"

if (-not (Test-Path $Schema)) {
  throw "Database schema not found: $Schema"
}
if (-not (Test-Path $InsightfaceObjects)) {
  throw "InsightFace data not found: $InsightfaceObjects (run uv sync first)"
}

$OrtDir = Join-Path $SitePackages "onnxruntime\capi"
if (-not (Test-Path $OrtDir)) {
  throw "onnxruntime not found under $OrtDir (run uv sync first)"
}

# Forward-slash paths work in Python on Windows and avoid escaping issues.
$SchemaPy = $Schema.Replace('\', '/')
$InsightPy = $InsightfaceObjects.Replace('\', '/')
$EntryPy = $Entry.Replace('\', '/')
$RootPy = $Root.Replace('\', '/')

# Spec filters GPU binaries that --collect-all onnxruntime would otherwise pull in
# (especially onnxruntime_providers_cuda.dll ~325MB + its cublas/cudart deps).
# onedir COLLECT: small api.exe + _internal/ — same Tauri layout as CUDA build.
$Spec = @"
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.building.build_main import Analysis
from PyInstaller.building.api import PYZ, EXE, COLLECT
from PyInstaller.utils.hooks import collect_all

datas = [
    (r'$SchemaPy', 'face_gallery/db'),
    (r'$InsightPy', 'objects'),
]
binaries = []
hiddenimports = [
    'face_gallery',
    'face_gallery.main',
    'face_gallery.config',
    'face_gallery.ml.model_setup',
    'face_gallery.ml.insightface_app',
    'face_gallery.ml.nvidia_dll_path',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
]
tmp_ret = collect_all('insightface')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

_GPU_NAME_FRAGMENTS = (
    'onnxruntime_providers_cuda',
    'onnxruntime_providers_tensorrt',
    'cublas',
    'cudart',
    'cudnn',
    'nvrtc',
    'nvinfer',
    'nvonnxparser',
    'nvidia',
)

def _is_gpu_artifact(name: str) -> bool:
    n = name.replace('\\', '/').lower()
    return any(frag in n for frag in _GPU_NAME_FRAGMENTS)

binaries = [b for b in binaries if not _is_gpu_artifact(str(b[0]))]
datas = [d for d in datas if not _is_gpu_artifact(str(d[0]))]

a = Analysis(
    [r'$EntryPy'],
    pathex=[r'$RootPy/src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'nvidia',
        'nvidia.cudnn',
        'nvidia.cublas',
        'nvidia.cuda_runtime',
        'nvidia.cuda_nvrtc',
        'nvidia.cuda_nvcc',
        'nvidia.cufft',
        'nvidia.curand',
        'nvidia.cusolver',
        'nvidia.cusparse',
        'nvidia.nccl',
        'nvidia.nvjitlink',
    ],
    noarchive=False,
    optimize=0,
)

a.binaries = [b for b in a.binaries if not _is_gpu_artifact(str(b[0]))]
a.datas = [d for d in a.datas if not _is_gpu_artifact(str(d[0]))]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='api',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name='api',
)
"@

Set-Content -Path $SpecPath -Value $Spec -Encoding UTF8

Write-Host "Running PyInstaller CPU onedir build..."
uv run pyinstaller --noconfirm --clean --distpath $DistDir --workpath $BuildDir $SpecPath

$SourceDir = Join-Path $DistDir "api"
$SourceExe = Join-Path $SourceDir "api.exe"
$SourceInternal = Join-Path $SourceDir "_internal"
if (-not (Test-Path $SourceExe)) {
  throw "PyInstaller output not found: $SourceExe"
}
if (-not (Test-Path $SourceInternal)) {
  throw "PyInstaller _internal not found: $SourceInternal"
}

$VerifyScript = @'
import sys
from pathlib import Path

root = Path(sys.argv[1])
forbidden = [
    "cudnn64_9.dll",
    "cudnn_engines_tensor_ir64_9.dll",
    "cublas64_12.dll",
    "cublasLt64_12.dll",
    "cudart64_12.dll",
    "onnxruntime_providers_cuda.dll",
    "onnxruntime_providers_tensorrt.dll",
]
names = [p.name.lower() for p in root.rglob("*") if p.is_file()]
print(f"Bundle files: {len(names)}")
found = []
for r in forbidden:
    hits = [n for n in names if r.lower() in n]
    print(("FOUND (bad)" if hits else "OK absent") + f" {r}" + (f" -> {hits[0]}" if hits else ""))
    if hits:
        found.append(r)

if found:
    raise SystemExit("CPU sidecar unexpectedly contains CUDA libs: " + ", ".join(found))
print("CPU bundle check passed (no NVIDIA / CUDA EP binaries)")
'@

$VerifyPath = Join-Path $BuildDir "verify_cpu_bundle.py"
New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
Set-Content -Path $VerifyPath -Value $VerifyScript -Encoding UTF8
uv run python $VerifyPath $SourceInternal
if ($LASTEXITCODE -ne 0) {
  throw "CPU bundle verification failed"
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
Write-Host "CPU sidecar installed (onedir):"
Write-Host "  $DestExe ($ExeMb MB)"
Write-Host "  $DestInternal ($InternalMb MB)"
Write-Host ""
Write-Host "Rebuild the installer from repo root: pnpm tauri:build"
Write-Host "Smoke CPU path (optional): .\dist\api\api.exe --test-detect <image.jpg>"
