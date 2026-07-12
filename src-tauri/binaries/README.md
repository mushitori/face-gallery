# Tauri sidecar binary (production only)

**Not required for `pnpm tauri:dev`.** In dev, start the API with `pnpm dev:api` (or `backend\scripts\dev-api.ps1`).

For a release installer, build **one** of:

- `pnpm build:api:cuda` — CUDA 12 / cuDNN onedir bundle
- `pnpm build:api:cpu` — CPU-only onedir bundle (no NVIDIA libs)

Both write the same paths (whichever you run last wins):

```text
src-tauri/binaries/api-x86_64-pc-windows-msvc.exe   # small launcher
src-tauri/binaries/_internal/                       # PyInstaller deps
```

Then from the repo root:

```powershell
pnpm tauri:build
```

That runs `tauri build --no-bundle` and packs the app + current sidecar with **Inno Setup** into:

```text
dist/installer/FaceGallery-<version>-x64-<cpu|cuda>-setup.exe
```

The installer places `api.exe` (not the triple-suffixed build name) next to `face-gallery.exe` — that is what Tauri’s `sidecar("api")` loads at runtime.

Requires [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`).

**Verify face detection** (optional):

```powershell
backend\dist\api\api.exe --test-detect "C:\path\to\photo.jpg"
```

Expected output: `OK faces=N size=WxH`
