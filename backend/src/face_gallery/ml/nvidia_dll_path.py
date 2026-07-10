from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# NVIDIA pip wheels (cu12) layout: site-packages/nvidia/<lib>/bin/*.dll
_NVIDIA_SUBPACKAGES = (
    "cudnn",
    "cublas",
    "cuda_runtime",
    "cuda_nvrtc",
    "cufft",
    "curand",
    "nvjitlink",
)

_path_bootstrapped = False
_dll_dir_handles: list[object] = []


def _site_packages_roots() -> list[Path]:
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str) and meipass:
        roots.append(Path(meipass))

    # Normal venv / installed package layout
    roots.append(Path(sys.prefix) / "Lib" / "site-packages")
    roots.append(Path(sys.prefix) / "lib" / "site-packages")

    # Resolve via importable nvidia.* packages (works even if layout differs)
    try:
        import importlib.util

        for name in _NVIDIA_SUBPACKAGES:
            spec = importlib.util.find_spec(f"nvidia.{name}")
            if spec is None or not spec.submodule_search_locations:
                continue
            for loc in spec.submodule_search_locations:
                roots.append(Path(loc))
    except Exception:  # noqa: BLE001
        pass

    # Dedupe while preserving order
    out: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root.resolve()) if root.exists() else str(root)
        if key in seen:
            continue
        seen.add(key)
        out.append(root)
    return out


def discover_nvidia_bin_dirs() -> list[Path]:
    """Return nvidia/*/bin directories that contain DLLs (venv or PyInstaller bundle)."""
    bins: list[Path] = []
    seen: set[str] = set()

    def _add(bin_dir: Path) -> None:
        if not bin_dir.is_dir():
            return
        if not any(bin_dir.glob("*.dll")):
            return
        key = str(bin_dir.resolve())
        if key in seen:
            return
        seen.add(key)
        bins.append(bin_dir)

    for root in _site_packages_roots():
        # root is .../site-packages or _MEIPASS
        nvidia_root = root / "nvidia" if (root / "nvidia").is_dir() else None
        if nvidia_root is not None:
            for sub in _NVIDIA_SUBPACKAGES:
                _add(nvidia_root / sub / "bin")
            for bin_dir in nvidia_root.glob("*/bin"):
                _add(bin_dir)

        # root is already .../nvidia/cudnn (from find_spec)
        if root.name in _NVIDIA_SUBPACKAGES:
            _add(root / "bin")
        if root.name == "bin" and root.parent.name in _NVIDIA_SUBPACKAGES:
            _add(root)

    return bins


def ensure_nvidia_dll_search_path() -> list[Path]:
    """Prepend bundled NVIDIA DLL dirs to this process PATH (not system env).

    cuDNN 9 lazily loads engine DLLs (e.g. cudnn_engines_tensor_ir64_9.dll).
    Those must be findable without requiring users to edit system PATH.
    Safe to call multiple times; only mutates the current process.
    """
    global _path_bootstrapped
    bins = discover_nvidia_bin_dirs()
    if not bins:
        logger.info("No bundled NVIDIA CUDA/cuDNN bin dirs found")
        return bins

    if _path_bootstrapped:
        return bins

    path_sep = os.pathsep
    current = os.environ.get("PATH", "")
    prefix = path_sep.join(str(p) for p in bins)
    os.environ["PATH"] = prefix + (path_sep + current if current else "")

    if hasattr(os, "add_dll_directory"):
        for bin_dir in bins:
            try:
                _dll_dir_handles.append(os.add_dll_directory(str(bin_dir)))
            except OSError as exc:
                logger.debug("add_dll_directory failed for %s: %s", bin_dir, exc)

    _path_bootstrapped = True
    logger.info(
        "Added %s NVIDIA DLL dir(s) to process PATH (in-process only): %s",
        len(bins),
        ", ".join(str(p) for p in bins),
    )
    return bins


def reset_nvidia_dll_search_path_state_for_tests() -> None:
    """Test helper: allow re-running bootstrap after PATH patches."""
    global _path_bootstrapped, _dll_dir_handles
    _path_bootstrapped = False
    _dll_dir_handles = []
