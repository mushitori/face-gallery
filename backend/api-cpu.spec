# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.building.build_main import Analysis
from PyInstaller.building.api import PYZ, EXE
from PyInstaller.utils.hooks import collect_all

datas = [
    (r'M:/projects/face-gallery/backend/src/face_gallery/db/schema.sql', 'face_gallery/db'),
    (r'M:/projects/face-gallery/backend/.venv/Lib/site-packages/insightface/data/objects', 'objects'),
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
    [r'M:/projects/face-gallery/backend/src/face_gallery/main.py'],
    pathex=[r'M:/projects/face-gallery/backend/src'],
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
