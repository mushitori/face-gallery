from __future__ import annotations

import logging
import threading
from typing import Any

from face_gallery.ml.model_setup import find_model_pack, resolve_model_root
from face_gallery.ml.nvidia_dll_path import ensure_nvidia_dll_search_path

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_app: Any | None = None

CUDA_PROVIDER = "CUDAExecutionProvider"
CPU_PROVIDER = "CPUExecutionProvider"


def reset_face_app_cache() -> None:
    global _app
    with _lock:
        _app = None


def _preload_cuda_dlls() -> None:
    """Ensure bundled NVIDIA bins are on process PATH, then preload CUDA/cuDNN."""
    ensure_nvidia_dll_search_path()

    import onnxruntime as ort

    preload = getattr(ort, "preload_dlls", None)
    if not callable(preload):
        logger.info("onnxruntime.preload_dlls not available; using process PATH only")
        return
    try:
        preload(cuda=True, cudnn=True)
        logger.info("Preloaded CUDA and cuDNN DLLs for onnxruntime-gpu")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to preload CUDA/cuDNN DLLs (%s); continuing", exc)


def resolve_onnx_providers() -> list[str]:
    """Prefer CUDA when the installed ORT build exposes it; always keep CPU."""
    import onnxruntime as ort

    _preload_cuda_dlls()

    available = ort.get_available_providers()
    logger.info("ONNX available providers: %s", available)

    if CUDA_PROVIDER in available:
        providers = [CUDA_PROVIDER, CPU_PROVIDER]
    else:
        providers = [CPU_PROVIDER]

    logger.info("Selecting providers: %s", providers)
    return providers


def _ctx_id_for_providers(providers: list[str]) -> int:
    return 0 if providers and providers[0] == CUDA_PROVIDER else -1


def _active_session_providers(app: Any) -> list[str] | None:
    """Best-effort read of providers actually registered on InsightFace ORT sessions."""
    models = getattr(app, "models", None)
    if not isinstance(models, dict) or not models:
        return None
    for model in models.values():
        session = getattr(model, "session", None)
        if session is None:
            continue
        get_providers = getattr(session, "get_providers", None)
        if callable(get_providers):
            try:
                return list(get_providers())
            except Exception:  # noqa: BLE001
                return None
    return None


def _primary_provider(providers: list[str]) -> str:
    return providers[0] if providers else CPU_PROVIDER


def _create_face_app(providers: list[str]) -> Any:
    from insightface.app import FaceAnalysis

    pack = find_model_pack()
    root = resolve_model_root(pack)
    app = FaceAnalysis(
        name=pack.name,
        root=str(root),
        providers=providers,
    )
    app.prepare(ctx_id=_ctx_id_for_providers(providers), det_size=(640, 640))
    return app


def _effective_providers(requested: list[str], app: Any) -> list[str]:
    """Providers actually in use; ORT may silently drop CUDA when CUDA libs are missing."""
    active = _active_session_providers(app)
    if active:
        return active
    return requested


def _log_ready(providers: list[str], *, note: str | None = None) -> None:
    primary = _primary_provider(providers)
    logger.info(
        "Face analysis ready using %s (session providers: %s)%s",
        primary,
        providers,
        f" {note}" if note else "",
    )


def get_face_app() -> Any:
    global _app
    if _app is not None:
        return _app
    with _lock:
        if _app is not None:
            return _app

        providers = resolve_onnx_providers()
        tried_cuda = providers[0] == CUDA_PROVIDER if providers else False

        try:
            app = _create_face_app(providers)
        except Exception as exc:
            if not tried_cuda:
                raise
            logger.warning(
                "CUDA provider init failed (%s); falling back to %s",
                exc,
                CPU_PROVIDER,
            )
            providers = [CPU_PROVIDER]
            app = _create_face_app(providers)
            _log_ready(providers, note=f"(CUDA init failed: {exc})")
            _app = app
            return _app

        effective = _effective_providers(providers, app)
        if tried_cuda and CUDA_PROVIDER not in effective:
            logger.warning(
                "CUDA was requested but sessions are on %s "
                "(CUDA/cuDNN runtime libs likely missing or mismatched); using CPU",
                effective,
            )
            _log_ready(effective, note="(CUDA unavailable at runtime)")
        elif tried_cuda:
            _log_ready(effective)
        else:
            _log_ready(effective, note="(CUDA unavailable)")
        _app = app
        return _app


def warmup() -> None:
    get_face_app()
