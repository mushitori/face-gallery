# Build FastAPI sidecar (CPU-oriented) from the same GPU venv.
# Skips NVIDIA CUDA/cuDNN wheels and strips ORT CUDA/TensorRT provider DLLs.
# Runtime falls back to CPUExecutionProvider when CUDA is unavailable.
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
$Spec = @"
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.building.build_main import Analysis
from PyInstaller.building.api import PYZ, EXE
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
    a.binaries,
    a.datas,
    [],
    name='api-cpu',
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
"@

Set-Content -Path $SpecPath -Value $Spec -Encoding UTF8

Write-Host "Running PyInstaller CPU build..."
uv run pyinstaller --noconfirm --clean --distpath $DistDir --workpath $BuildDir $SpecPath

$SourceExe = Join-Path $DistDir "api-cpu.exe"
if (-not (Test-Path $SourceExe)) {
  throw "PyInstaller output not found: $SourceExe"
}

$VerifyScript = @'
import sys
from pathlib import Path

exe = Path(sys.argv[1])
forbidden = [
    "cudnn64_9.dll",
    "cudnn_engines_tensor_ir64_9.dll",
    "cublas64_12.dll",
    "cublasLt64_12.dll",
    "cudart64_12.dll",
    "onnxruntime_providers_cuda.dll",
    "onnxruntime_providers_tensorrt.dll",
]
try:
    from PyInstaller.archive.readers import CArchiveReader
except ImportError:
    from PyInstaller.loader.pyimod01_archive import ZlibArchiveReader as CArchiveReader  # type: ignore

reader = CArchiveReader(str(exe))
toc = getattr(reader, "toc", None) or getattr(reader, "_toc", None)
if toc is None:
    raise SystemExit("Could not read PyInstaller archive TOC")

names = []
if isinstance(toc, dict):
    names = [str(k).replace("\\", "/").lower() for k in toc.keys()]
else:
    for entry in toc:
        if isinstance(entry, (tuple, list)) and entry:
            names.append(str(entry[0]).replace("\\", "/").lower())
        else:
            names.append(str(entry).replace("\\", "/").lower())

print(f"Archive entries: {len(names)}")
found = []
for r in forbidden:
    hits = [n for n in names if r.lower() in n]
    print(("FOUND (bad)" if hits else "OK absent") + f" {r}" + (f" -> {hits[0]}" if hits else ""))
    if hits:
        found.append(r)

if found:
    raise SystemExit("CPU sidecar unexpectedly contains GPU libs: " + ", ".join(found))
print("CPU bundle check passed (no NVIDIA / CUDA EP binaries)")
'@

$VerifyPath = Join-Path $BuildDir "verify_cpu_bundle.py"
New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
Set-Content -Path $VerifyPath -Value $VerifyScript -Encoding UTF8
uv run python $VerifyPath $SourceExe
if ($LASTEXITCODE -ne 0) {
  throw "CPU bundle verification failed"
}

$TargetName = "api-x86_64-pc-windows-msvc.exe"
Copy-Item $SourceExe (Join-Path $OutDir $TargetName) -Force
$SizeMb = [math]::Round((Get-Item $SourceExe).Length / 1MB, 1)
$GpuExe = Join-Path $DistDir "api.exe"
$GpuNote = ""
if (Test-Path $GpuExe) {
  $GpuMb = [math]::Round((Get-Item $GpuExe).Length / 1MB, 1)
  $GpuNote = " (GPU api.exe for comparison: $GpuMb MB)"
}
Write-Host "CPU sidecar built: $(Join-Path $OutDir $TargetName) ($SizeMb MB)"
Write-Host ""
Write-Host "Rebuild the installer from repo root: pnpm tauri:build"
Write-Host "Smoke CPU path (optional): .\dist\api-cpu.exe --test-detect <image.jpg>"
