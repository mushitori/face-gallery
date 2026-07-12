# Face Gallery

Face Gallery is a **privacy-first desktop app** for Windows that helps you organize large photo collections by the people in them — without sending a single byte to the cloud.

Most photo apps that group faces by person rely on online services: your images are uploaded, processed on someone else’s servers, and often used to train models or serve ads. Face Gallery takes the opposite approach. You point it at folders on your PC, it scans them locally with on-device face recognition, and builds a searchable index of **people** and **photos** that lives entirely on your machine.

### Why we built this

Personal photo libraries are sensitive. They contain family, friends, locations, and moments you may never want on a third-party server. We built Face Gallery for people who want **“find every photo of this person”** convenience without trading away privacy.

- **Your photos never leave your device** — originals stay where they are; the app reads them from disk and never uploads them.
- **Face detection and clustering run locally** — powered by [InsightFace](https://github.com/deepinsight/insightface) and ONNX Runtime on your device, not a remote API.
- **Your index is local** — libraries, face embeddings, thumbnails, and scan history are stored in a SQLite database under your user profile, not in someone else’s cloud.
- **No account, no telemetry, no subscription** — install the app, add folders, and use it offline once models are downloaded.

The only network use is a **one-time download** of open face-recognition model weights (~200 MB) on first launch. After that, you can disconnect from the internet and keep scanning and browsing as usual.

### How it works

1. **Add a library** — choose a folder of photos (JPEG, PNG, etc.) on your computer.
2. **Scan** — Face Gallery walks the folder, detects faces in each image, and groups similar faces into **people** using embedding clustering.
3. **Browse** — open the people grid, pick someone, and scroll through every photo they appear in. Use the lightbox to view full-size images from their original paths on disk.

Scans run in a background queue with progress, pause/resume, and history — so you can add several libraries or rescan after copying new photos without losing your place.

Built with **Vue 3 + Tauri v2** (UI), **FastAPI + SQLite** (local API and index), and **InsightFace** (face ML). See [Stack](#stack) below for details.

## Get Started

The easiest way to use Face Gallery is to install the Windows app from the latest release — no Python, Node, or Rust setup required.

Face Gallery ships **two installers**. Pick one:

| Installer | When to use |
|-----------|-------------|
| `FaceGallery-*-x64-cpu-setup.exe` | Works on any Windows PC. Face detection runs on the CPU. |
| `FaceGallery-*-x64-cuda-setup.exe` | For PCs with an **NVIDIA GPU** and a recent driver. Face detection uses **CUDA** acceleration (much faster scans on large libraries). |

1. **Download** the installer you want from the [latest release](https://github.com/mushitori/face-gallery/releases/latest).
2. **Run the setup `.exe`** and follow the wizard.
3. **Launch Face Gallery** from the Start menu.

**Which should I choose?**

- Prefer **CUDA** if you have an NVIDIA GPU — scanning and face detection are significantly faster.
- Prefer **CPU** if you don’t have an NVIDIA GPU, or you want the smaller/simpler install.
- The CUDA build still falls back to CPU automatically if a compatible GPU isn’t available at runtime.

**First launch**

- The app needs a one-time internet connection to download face-recognition models (~200 MB). This usually takes 4–5 minutes; the window may show a loading state while the bundled API starts and models download.
- After that, everything runs locally — your photos and face data stay on your machine.

**Requirements**

- Windows 10 or 11 (64-bit)
- [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) (often already installed on Windows 11)
- For the **CUDA** installer: a recent NVIDIA driver (Game Ready or Studio). No separate CUDA Toolkit install is required.

To build from source or run in development mode, see [Development](#development) below.


## Features

- **Local photo libraries** — add one or more folders; photos are referenced by path, not copied into the app
- **On-device face detection** — InsightFace `buffalo_l` finds faces and computes embeddings without cloud calls; optional **CUDA** acceleration on NVIDIA GPUs
- **Automatic people grouping** — similar faces cluster into persons you can browse and name
- **Fast browsing** — virtualized photo grids and a lightbox for comfortable review of large libraries
- **Scan queue** — FIFO jobs with progress, history, pause/cancel/resume, and safe recovery after restarts
- **Offline-ready** — after the initial model download, the app works fully offline

## Stack

| Layer | Tech |
|-------|------|
| Desktop shell | Tauri v2 |
| UI | Vue 3, TypeScript, Vite, Pinia |
| API | FastAPI, SQLite |
| ML | InsightFace (`buffalo_l`), ONNX Runtime |

## Development

### Project layout

| Path | Role |
|------|------|
| `frontend/` | Vue + TypeScript + Vite UI |
| `backend/` | FastAPI, ML, SQLite (`uv` venv) |
| `src-tauri/` | Tauri shell (spawn sidecar, dialogs) |

### Prerequisites (Windows)

- [Node.js](https://nodejs.org/) 20+
- [pnpm](https://pnpm.io/) 9+
- [uv](https://docs.astral.sh/uv/) (Python 3.11)
- [Rust](https://rustup.rs/) + MSVC (for Tauri builds only)
- **New terminal** after installing Rust so `cargo` is on `PATH` (`%USERPROFILE%\.cargo\bin`)
- Network access on first API startup (InsightFace `buffalo_l` models download automatically; see [Offline models](#offline-models))


### 1. Backend (terminal 1)

```powershell
cd backend
uv sync
cd ../
pnpm dev:api
```

API: http://127.0.0.1:28765/docs

### 2. Install frontend packages (terminal 2)

```powershell
cd frontend
pnpm install
cd ../
pnpm dev:api
```

When running `pnpm install` in `frontend/` it may prompt to allow `esbuild` build scripts — accept, or run `pnpm approve-builds` in `frontend/`.

### 3. Tauri desktop (terminal 2)

Start the API first, then from the **repo root** (not `frontend/`):

```powershell
pnpm install
pnpm tauri:dev
```

In **debug** mode, Tauri does not spawn Python; it waits for the API from step 1. No Python `.exe` sidecar is needed for dev.

## Troubleshooting

**`WinError 10013` or port in use** — Another process is holding the API port. Check with `netstat -ano | findstr :28765`, then stop that PID in Task Manager, or use a different port:

```powershell
$env:FACE_GALLERY_API_PORT = "28766"
.\scripts\dev-api.ps1
```

Update `frontend/.env` to match: `VITE_API_BASE=http://127.0.0.1:28766`

**Tauri: "Couldn't recognize the current folder"** — Run `pnpm tauri:dev` from `face-gallery/` (repo root), not from `frontend/`.

**`cargo` not found** — Close and reopen PowerShell (or VS Code/Cursor terminal) after `rustup` install.

## Build Windows installer from source

Complete steps after cloning the repo. All commands assume **PowerShell** and that you run `pnpm` commands from the **repo root** (`face-gallery/`), not from `frontend/`.

### 1. Install prerequisites

Install these once on your build machine:

| Tool | Purpose | Install |
|------|---------|---------|
| Node.js 20+ | Frontend + Tauri CLI | [nodejs.org](https://nodejs.org/) |
| pnpm 9+ | JS package manager | [pnpm.io](https://pnpm.io/installation) |
| uv | Python 3.11 + backend deps | [docs.astral.sh/uv](https://docs.astral.sh/uv/) |
| Rust + MSVC | Tauri desktop shell | [rustup.rs](https://rustup.rs/) (select **Desktop development with C++** in Visual Studio Build Tools if prompted) |

Close and reopen your terminal after installing Rust so `cargo` is on `PATH` (`%USERPROFILE%\.cargo\bin`).

### 2. Clone and enter the repo

```powershell
git clone https://github.com/mushitori/face-gallery.git
cd face-gallery
```

### 3. Install JavaScript dependencies

```powershell
pnpm install
```

If prompted about `esbuild` build scripts, accept the prompt or run `pnpm approve-builds` inside `frontend/`.

### 4. Install Python dependencies

```powershell
cd backend
uv sync
cd ..
```

### 5. Build the Python API sidecar

The release app bundles the FastAPI backend as a standalone `.exe` (users do not need Python installed).

```powershell
pnpm build:api:cuda
# or: pnpm build:api:cpu
```

This creates a PyInstaller **onedir** layout (CPU and CUDA builds share the same paths; last build wins):

```text
src-tauri/binaries/api-x86_64-pc-windows-msvc.exe
src-tauri/binaries/_internal/
```

Tauri bundles the exe via `externalBin` and `_internal` via `resources` in [`src-tauri/tauri.conf.json`](src-tauri/tauri.conf.json). Windows installers are built with **Inno Setup** (`pnpm tauri:build`) because the CUDA sidecar exceeds MSI size limits.

### 6. Build the Windows installer

```powershell
pnpm tauri:build
```

This command:

1. Builds the Vue UI into `frontend/dist/` (via `beforeBuildCommand` in Tauri config)
2. Compiles the Rust app in release mode
3. Bundles the UI, Tauri shell, and Python sidecar into a Windows installer

The first build can take several minutes while Rust compiles dependencies.

### 7. Find the output

The Inno Setup installer is written to:

`dist/installer/`

Typical artifacts:

| File | Description |
|------|-------------|
| `FaceGallery-*-x64-cpu-setup.exe` | CPU installer (if you ran `pnpm build:api:cpu`) |
| `FaceGallery-*-x64-cuda-setup.exe` | CUDA installer (if you ran `pnpm build:api:cuda`) |

Run the setup `.exe` on any Windows PC to install Face Gallery. The installed app does not require Python, Node, or Rust on the target machine.

### 8. First run on an installed app

- **WebView2** — Windows 10/11 usually has it; if the app fails to open, install the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).
- **Face models** — On first launch, the bundled API downloads InsightFace `buffalo_l` to `%LOCALAPPDATA%\FaceGallery\models\buffalo_l\` (network required once). See [Offline models](#offline-models) for fully offline setup.
- **User data** — Database and thumbnails live in `%LOCALAPPDATA%\FaceGallery\`.

### Build troubleshooting

| Problem | What to do |
|---------|------------|
| `cargo` not found | Reopen terminal after `rustup` install |
| Sidecar script fails | Run `uv sync` in `backend/`; ensure PyInstaller is available via dev deps |
| `sidecar("api")` / health timeout in release | Rebuild API with `pnpm build:api:cuda` or `pnpm build:api:cpu`, then `pnpm tauri:build`. Installer must include `api.exe` + `_internal/` (onedir). |
| App opens but shows "Not Responding" | Fixed in recent builds: sidecar startup no longer blocks the UI thread. Rebuild API + installer. First launch may take 1–2 minutes while models load in the background. |
| Old icon in release build | Run `cargo clean` in `src-tauri/`, then `pnpm tauri:build` again |
| Build succeeds but scan fails on first run | Allow network once for model download, or pre-place models (see [Offline models](#offline-models)) |

### Dev vs production

| | Development | Production build |
|--|-------------|------------------|
| Command | `pnpm tauri:dev` + `pnpm dev:api` (or `backend\scripts\dev-api.ps1`) | `pnpm tauri:build` |
| API | Separate Python process you start manually | Bundled `api.exe` sidecar auto-started |
| Sidecar `.exe` in `binaries/` | Not required | **Required** before `tauri:build` |

## Scan queue

- One global worker runs scans **FIFO** (`queued` → `indexing` → `clustering` → `done`/`failed`).
- `POST /libraries/{id}/scan` only enqueues; returns **409** if that library already has a job in `queued`, `indexing`, or `clustering`.
- On API startup, jobs stuck in `indexing`/`clustering` are reset to `queued` and picked up again.
- UI: **Home** (libraries + scan actions), **Scans** (`/scans`) for active job, pending queue, and history.
- Face detection uses **CUDA 12** via `onnxruntime-gpu` 1.26.x when `CUDAExecutionProvider` loads; otherwise it falls back to **CPU**. CUDA/cuDNN DLLs come from pip wheels and are put on the **process PATH at runtime** (no system PATH / toolkit setup for end users). Startup logs show which provider is active.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/jobs/dashboard` | Active + queue + history |
| GET | `/jobs?bucket=active\|queue\|history` | Job lists |
| GET | `/jobs/{id}` | Single job (+ queue position if queued) |
| POST | `/libraries/{id}/scan?force=` | Enqueue scan |

## Smoke test checklist

- [ ] `uv run pytest` in `backend/` passes
- [ ] `GET /health` returns `ok`
- [ ] Add library folder via UI or `POST /libraries`
- [ ] Enqueue two scans (different libraries): one active, one pending on `/scans`
- [ ] Second `POST /scan` on same library while first is queued → 409
- [ ] Restart API during scan: job returns to queue and completes
- [ ] Scan job completes; `GET /persons?library_id=` returns thumbnails
- [ ] Click person; photo grid loads without rescan
- [ ] Quit app; no zombie `python`/`api.exe` (use `POST /shutdown` in prod)

## Configuration

Environment prefix `FACE_GALLERY_`:

| Variable | Default |
|----------|---------|
| `FACE_GALLERY_API_PORT` | `28765` |
| `FACE_GALLERY_MODEL_DIR` | auto (`%LOCALAPPDATA%\FaceGallery\models\buffalo_l\`, or repo bundle if present) |
| `FACE_GALLERY_DBSCAN_EPS` | `0.45` |
| `FACE_GALLERY_SCAN_RESIZE_LONG_EDGE` | `1024` |

Data directory: `%LOCALAPPDATA%\FaceGallery\` (database + thumb cache).

## Offline models

On first API startup, the backend downloads InsightFace `buffalo_l` into `%LOCALAPPDATA%\FaceGallery\models\buffalo_l\` (requires network once). On every restart it verifies required model files are present and re-downloads if any are missing. If download fails, the API exits immediately.

If you see an extra nested `models\models\buffalo_l` folder from an older build, restart the API once — it will move `.onnx` files to the correct location automatically.

For fully offline installs, extract [buffalo_l.zip](https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip) into `backend/models/buffalo_l/` or `%LOCALAPPDATA%\FaceGallery\models\buffalo_l\` before starting the API.

## Third-party models

Face detection uses the InsightFace [`buffalo_l`](https://github.com/deepinsight/insightface) model pack. Download and license terms are provided by the InsightFace project. Model binaries are not included in this repository.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) — free to use, modify, and distribute.
