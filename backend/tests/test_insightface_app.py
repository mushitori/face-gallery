from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from face_gallery.ml import insightface_app as ia


@pytest.fixture(autouse=True)
def _clear_face_app_cache() -> None:
    ia.reset_face_app_cache()
    yield
    ia.reset_face_app_cache()


def test_resolve_onnx_providers_prefers_cuda() -> None:
    with (
        patch.object(ia, "_preload_cuda_dlls"),
        patch("onnxruntime.get_available_providers", return_value=[
            "TensorrtExecutionProvider",
            "CUDAExecutionProvider",
            "CPUExecutionProvider",
        ]),
    ):
        assert ia.resolve_onnx_providers() == [
            "CUDAExecutionProvider",
            "CPUExecutionProvider",
        ]


def test_resolve_onnx_providers_cpu_only_when_cuda_absent() -> None:
    with (
        patch.object(ia, "_preload_cuda_dlls"),
        patch(
            "onnxruntime.get_available_providers",
            return_value=["CPUExecutionProvider"],
        ),
    ):
        assert ia.resolve_onnx_providers() == ["CPUExecutionProvider"]


def test_preload_calls_nvidia_path_bootstrap() -> None:
    with (
        patch.object(ia, "ensure_nvidia_dll_search_path") as path_mock,
        patch("onnxruntime.preload_dlls") as preload_mock,
    ):
        ia._preload_cuda_dlls()
    path_mock.assert_called_once()
    preload_mock.assert_called_once_with(cuda=True, cudnn=True)


def test_get_face_app_uses_cuda_when_available() -> None:
    fake_app = MagicMock()
    fake_session = MagicMock()
    fake_session.get_providers.return_value = [
        "CUDAExecutionProvider",
        "CPUExecutionProvider",
    ]
    fake_app.models = {"detection": MagicMock(session=fake_session)}

    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CUDAExecutionProvider", "CPUExecutionProvider"],
        ),
        patch.object(ia, "_create_face_app", return_value=fake_app) as create_mock,
    ):
        app = ia.get_face_app()

    assert app is fake_app
    create_mock.assert_called_once_with(
        ["CUDAExecutionProvider", "CPUExecutionProvider"]
    )
    # Cached singleton
    assert ia.get_face_app() is fake_app
    assert create_mock.call_count == 1


def test_get_face_app_detects_silent_cuda_fallback_to_cpu() -> None:
    """ORT lists CUDA as available but sessions end up CPU-only (missing CUDA DLLs)."""
    fake_app = MagicMock()
    fake_session = MagicMock()
    fake_session.get_providers.return_value = ["CPUExecutionProvider"]
    fake_app.models = {"detection": MagicMock(session=fake_session)}

    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CUDAExecutionProvider", "CPUExecutionProvider"],
        ),
        patch.object(ia, "_create_face_app", return_value=fake_app),
        patch.object(ia.logger, "warning") as warn_mock,
        patch.object(ia.logger, "info") as info_mock,
    ):
        app = ia.get_face_app()

    assert app is fake_app
    assert any("CUDA was requested" in str(c) for c in warn_mock.call_args_list)
    assert any(
        "CPUExecutionProvider" in str(c) and "CUDA unavailable at runtime" in str(c)
        for c in info_mock.call_args_list
    )


def test_get_face_app_cpu_only_when_cuda_unavailable() -> None:
    fake_app = MagicMock()
    fake_app.models = {}

    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CPUExecutionProvider"],
        ),
        patch.object(ia, "_create_face_app", return_value=fake_app) as create_mock,
    ):
        app = ia.get_face_app()

    assert app is fake_app
    create_mock.assert_called_once_with(["CPUExecutionProvider"])


def test_get_face_app_falls_back_when_cuda_init_fails() -> None:
    fake_cpu_app = MagicMock()
    fake_cpu_app.models = {}

    def create_side_effect(providers: list[str]) -> MagicMock:
        if providers[0] == "CUDAExecutionProvider":
            raise RuntimeError("CUDA libs missing")
        return fake_cpu_app

    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CUDAExecutionProvider", "CPUExecutionProvider"],
        ),
        patch.object(ia, "_create_face_app", side_effect=create_side_effect) as create_mock,
    ):
        app = ia.get_face_app()

    assert app is fake_cpu_app
    assert create_mock.call_count == 2
    create_mock.assert_any_call(
        ["CUDAExecutionProvider", "CPUExecutionProvider"]
    )
    create_mock.assert_any_call(["CPUExecutionProvider"])


def test_get_face_app_rethrows_when_cpu_init_fails() -> None:
    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CPUExecutionProvider"],
        ),
        patch.object(
            ia,
            "_create_face_app",
            side_effect=RuntimeError("model pack missing"),
        ),
    ):
        with pytest.raises(RuntimeError, match="model pack missing"):
            ia.get_face_app()


def test_reset_face_app_cache_clears_singleton() -> None:
    first = MagicMock()
    second = MagicMock()

    with (
        patch.object(
            ia,
            "resolve_onnx_providers",
            return_value=["CPUExecutionProvider"],
        ),
        patch.object(ia, "_create_face_app", side_effect=[first, second]) as create_mock,
    ):
        assert ia.get_face_app() is first
        ia.reset_face_app_cache()
        assert ia.get_face_app() is second

    assert create_mock.call_count == 2


def test_ctx_id_for_providers() -> None:
    assert ia._ctx_id_for_providers(["CUDAExecutionProvider", "CPUExecutionProvider"]) == 0
    assert ia._ctx_id_for_providers(["CPUExecutionProvider"]) == -1
    assert ia._ctx_id_for_providers([]) == -1
