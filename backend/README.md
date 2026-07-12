# Face Gallery API

FastAPI backend for offline face detection, clustering, and photo indexing.

Face detection prefers **CUDA 12** (`CUDAExecutionProvider`) via `onnxruntime-gpu` **1.26.x** + **cuDNN 9** (`[cuda,cudnn]` extras), and falls back to **CPU** automatically. Startup logs show which provider is active.

> **Do not use `onnxruntime-gpu` 1.27+** with a CUDA 12 toolkit — 1.27 targets CUDA 13 (`cublasLt64_13.dll`). This project pins `>=1.26.0,<1.27`.

---

## GPU without system PATH / CUDA toolkit (shipping model)

End users of the **installed app** should **not** need to:

- install the CUDA toolkit
- install a cuDNN zip
- edit system `PATH` or environment variables

How it works:

1. `uv sync` / the sidecar build pulls NVIDIA pip wheels (`nvidia-cudnn-cu12`, `nvidia-cublas-cu12`, …) into the environment or PyInstaller bundle.
2. At API startup, [`nvidia_dll_path.ensure_nvidia_dll_search_path()`](src/face_gallery/ml/nvidia_dll_path.py) finds `nvidia/*/bin` (venv or frozen `_MEIPASS`) and **prepends them to the current process `PATH` only**.
3. Then `onnxruntime.preload_dlls(cuda=True, cudnn=True)` loads the libraries.
4. When the process exits, nothing permanent was changed on the machine.

**User requirement for GPU:** a normal NVIDIA **driver** (GeForce Game Ready / Studio). No GPU → automatic CPU fallback.

The sidecar build script collects these libs with `--collect-all nvidia` (large binary; expected).

---

## Prerequisites (Windows, developers)

| Requirement | Notes |
|-------------|--------|
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.11+ and manages `.venv` |
| NVIDIA GPU + recent driver | Optional; without GPU the API still runs on CPU |
| System CUDA 12.x toolkit | **Optional** for developers; not required if pip CUDA/cuDNN wheels are synced |
| Network (first run) | Downloads InsightFace `buffalo_l` models (~200 MB) once |

cuDNN 9 for CUDA 12 comes from pip (`nvidia-cudnn-cu12`) when you `uv sync`.

Optional checks:

```powershell
nvidia-smi
```

---

## Clean reinstall (from scratch)

Use this when onboarding someone new, after a broken GPU setup, or when switching CUDA/ORT versions.

### 1. Open a terminal in `backend/`

```powershell
cd M:\projects\face-gallery\backend
```

(Adjust the path to your clone.)

### 2. Remove the old virtualenv (optional but recommended for a true clean install)

```powershell
Remove-Item -Recurse -Force .\.venv -ErrorAction SilentlyContinue
```

### 3. Sync dependencies (CPU + GPU CUDA 12 stack)

```powershell
uv sync
```

This installs:

- App deps from `pyproject.toml`
- `onnxruntime-gpu` **1.26.x** (CUDA 12 build)
- NVIDIA pip wheels: `nvidia-cuda-*-cu12`, `nvidia-cudnn-cu12` (cuDNN 9), etc.
- Dev tools (pytest, ruff, …) from the `dev` dependency group

`uv sync` can download **~1–2 GB** the first time (ORT GPU + CUDA/cuDNN wheels). That is expected.

### 4. Verify ONNX Runtime + CUDA libs

```powershell
uv run python -c "from face_gallery.ml.nvidia_dll_path import ensure_nvidia_dll_search_path; import onnxruntime as ort; print(ensure_nvidia_dll_search_path()); print(ort.__version__); ort.preload_dlls(cuda=True, cudnn=True); print(ort.get_available_providers())"
```

Expect `nvidia\...\bin` paths printed, version `1.26.x`, and `CUDAExecutionProvider` in the provider list.

If `CUDAExecutionProvider` is missing, you likely installed a CPU-only `onnxruntime` wheel by mistake. This repo overrides InsightFace’s CPU `onnxruntime` dep — re-run `uv sync` from `backend/` and confirm `uv pip list` shows `onnxruntime-gpu` and **not** a conflicting `onnxruntime` package.

### 5. Start the API

```powershell
.\scripts\dev-api.ps1
```

Or from the repo root:

```powershell
pnpm dev:api
```

Or manually:

```powershell
uv run uvicorn face_gallery.main:app --host 127.0.0.1 --port 28765
```

API docs: http://127.0.0.1:28765/docs

### 6. Confirm GPU in startup logs

**Success (CUDA active):**

```text
INFO ... Added N NVIDIA DLL dir(s) to process PATH (in-process only): ...
INFO ... Preloaded CUDA and cuDNN DLLs for onnxruntime-gpu
INFO ... Selecting providers: ['CUDAExecutionProvider', 'CPUExecutionProvider']
Applied providers: ['CUDAExecutionProvider', 'CPUExecutionProvider'], ...
INFO ... Face analysis ready using CUDAExecutionProvider (session providers: ['CUDAExecutionProvider', 'CPUExecutionProvider'])
```

On a **rescan**, you should **not** see `Could not locate cudnn_engines_tensor_ir64_9.dll`. If you do, the process PATH bootstrap did not find the pip `nvidia/cudnn/bin` folder.

**OK but CPU-only** (no NVIDIA driver / no GPU):

```text
Applied providers: ['CPUExecutionProvider'], ...
INFO ... Face analysis ready using CPUExecutionProvider ...
```

---

## Sidecar / installer (CUDA bundled)

```powershell
cd backend
.\scripts\build-api-cuda.ps1
```

Then from repo root: `pnpm tauri:build`.

The script:

1. Checks required CUDA/cuDNN DLLs exist in `.venv` (including `cudnn_engines_tensor_ir64_9.dll`)
2. Bundles every `nvidia/*/bin` file into a PyInstaller **onedir** (`api.exe` + `_internal/`, layout preserved)
3. Collects `onnxruntime` (includes `onnxruntime_providers_cuda.dll`)
4. Uses `--noupx` so CUDA DLLs are not broken by compression
5. Verifies `_internal` contains CUDA + cuDNN engine libs before installing into `src-tauri/binaries/`

Runtime still uses in-process PATH only — installers do not modify the user’s system environment.

Expect a **much larger** `_internal` tree than a CPU-only build (often ~2+ GB total). Onedir keeps each file under the MSI 2 GiB limit.

Optional smoke test after build:

```powershell
.\dist\api\api.exe --test-detect path\to\photo.jpg
```

Look for `CUDAExecutionProvider` / no `cudnn_engines_tensor_ir64_9.dll` errors.

---

## Why these versions?

| Piece | Version | Why |
|-------|---------|-----|
| `onnxruntime-gpu` | 1.26.x (`<1.27`) | Last PyPI line built for **CUDA 12**; 1.27 wants **CUDA 13** |
| cuDNN | 9.x (`nvidia-cudnn-cu12`) | Required by ORT’s CUDA EP for CNN ops (convolutions, etc.) |
| DLL discovery | in-process PATH | Avoids system PATH; required for cuDNN 9 engine DLLs |

cuDNN is needed because CUDA alone provides low-level GPU math; face models need DNN kernels that ORT’s CUDA provider calls through cuDNN. cuDNN 9 also lazy-loads engine DLLs (e.g. `cudnn_engines_tensor_ir64_9.dll`) — those must be on the **process** library path.

---

## Tests

```powershell
cd backend
uv run pytest -q
```

---

## Clustering mode

After indexing, faces are grouped into people. Control the strategy with:

| Setting | Env | Default | Behavior |
|---------|-----|---------|----------|
| `cluster_mode` | `FACE_GALLERY_CLUSTER_MODE` | `incremental` | Assign only new (`person_id IS NULL`) faces; keep existing links and names |
| | | `full` | Full-library DBSCAN + rematch (slower; useful to A/B or repair) |

```powershell
$env:FACE_GALLERY_CLUSTER_MODE = "full"   # then restart the API
```

Scan `force=true` only re-runs detection on every image; it does **not** change clustering mode.

---

## Common problems

| Symptom | Cause | Fix |
|---------|--------|-----|
| `cublasLt64_13.dll` missing | ORT 1.27+ (CUDA 13) on a CUDA 12 machine | Stay on `onnxruntime-gpu>=1.26,<1.27`; `uv sync` |
| `cudnn_engines_tensor_ir64_9.dll` not found during scan | Engine DLL not on process PATH | Restart API after pulling `nvidia_dll_path` changes; confirm “Added N NVIDIA DLL dir(s)” in logs |
| `Applied providers: ['CPUExecutionProvider']` only | No driver / CUDA EP unavailable | Install/update NVIDIA driver; check preload log line |
| `module 'onnxruntime' has no attribute 'InferenceSession'` | Broken mix of CPU + GPU wheels | Delete `.venv`, `uv sync` again; never install both `onnxruntime` and `onnxruntime-gpu` |
| Port in use / `WinError 10013` | Something else on `28765` | `$env:FACE_GALLERY_API_PORT = "28766"` then restart |
| Models missing on first run | No network / incomplete download | Allow network once, or place `buffalo_l` under `%LOCALAPPDATA%\FaceGallery\models\buffalo_l\` |

---

## Useful paths

| Path | Purpose |
|------|---------|
| `backend/.venv/` | Local Python env (safe to delete and recreate) |
| `backend/.venv/Lib/site-packages/nvidia/*/bin/` | Bundled CUDA/cuDNN DLLs (dev) |
| `%LOCALAPPDATA%\FaceGallery\` | DB, thumbs, downloaded models |
| `%LOCALAPPDATA%\FaceGallery\models\buffalo_l\` | InsightFace model pack |

---

## Related docs

- Root [README.md](../README.md) — full app / Tauri / installer
- [ONNX Runtime install (CUDA 12.x)](https://onnxruntime.ai/docs/install/#cuda-12x)
- [CUDA Execution Provider requirements](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements)
