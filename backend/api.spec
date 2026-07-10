# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('M:\\projects\\face-gallery\\backend\\src\\face_gallery\\db\\schema.sql', 'face_gallery/db'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\insightface\\data\\objects', 'objects')]
binaries = [('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cublas\\bin\\cublas64_12.dll', 'nvidia/cublas/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cublas\\bin\\cublasLt64_12.dll', 'nvidia/cublas/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cublas\\bin\\nvblas64_12.dll', 'nvidia/cublas/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cuda_nvrtc\\bin\\nvrtc-builtins64_129.dll', 'nvidia/cuda_nvrtc/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cuda_nvrtc\\bin\\nvrtc64_120_0.alt.dll', 'nvidia/cuda_nvrtc/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cuda_nvrtc\\bin\\nvrtc64_120_0.dll', 'nvidia/cuda_nvrtc/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cuda_runtime\\bin\\cudart64_12.dll', 'nvidia/cuda_runtime/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_adv64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_cnn64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_engines_precompiled64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_engines_runtime_compiled64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_engines_tensor_ir64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_ext64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_graph64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_heuristic64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cudnn\\bin\\cudnn_ops64_9.dll', 'nvidia/cudnn/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cufft\\bin\\cufft64_11.dll', 'nvidia/cufft/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\cufft\\bin\\cufftw64_11.dll', 'nvidia/cufft/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\curand\\bin\\curand64_10.dll', 'nvidia/curand/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\curand\\bin\\__init__.py', 'nvidia/curand/bin'), ('M:\\projects\\face-gallery\\backend\\.venv\\Lib\\site-packages\\nvidia\\nvjitlink\\bin\\nvJitLink_120_0.dll', 'nvidia/nvjitlink/bin')]
hiddenimports = ['face_gallery', 'face_gallery.main', 'face_gallery.config', 'face_gallery.ml.model_setup', 'face_gallery.ml.insightface_app', 'face_gallery.ml.nvidia_dll_path', 'uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto', 'uvicorn.protocols', 'uvicorn.protocols.http', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan', 'uvicorn.lifespan.on']
tmp_ret = collect_all('insightface')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['M:\\projects\\face-gallery\\backend\\src\\face_gallery\\main.py'],
    pathex=['M:\\projects\\face-gallery\\backend\\src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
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
