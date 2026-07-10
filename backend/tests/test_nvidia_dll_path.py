from __future__ import annotations

import os
from pathlib import Path

import pytest

from face_gallery.ml import nvidia_dll_path as ndp


@pytest.fixture(autouse=True)
def _reset_bootstrap_state() -> None:
    ndp.reset_nvidia_dll_search_path_state_for_tests()
    yield
    ndp.reset_nvidia_dll_search_path_state_for_tests()


def test_discover_nvidia_bin_dirs_from_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = tmp_path / "Lib" / "site-packages"
    cudnn_bin = site / "nvidia" / "cudnn" / "bin"
    cublas_bin = site / "nvidia" / "cublas" / "bin"
    cudnn_bin.mkdir(parents=True)
    cublas_bin.mkdir(parents=True)
    (cudnn_bin / "cudnn_engines_tensor_ir64_9.dll").write_bytes(b"x")
    (cublas_bin / "cublas64_12.dll").write_bytes(b"x")
    # empty bin should be ignored
    empty = site / "nvidia" / "cuda_runtime" / "bin"
    empty.mkdir(parents=True)

    monkeypatch.setattr(ndp.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(ndp, "_site_packages_roots", lambda: [site])

    bins = ndp.discover_nvidia_bin_dirs()
    assert cudnn_bin.resolve() in {p.resolve() for p in bins}
    assert cublas_bin.resolve() in {p.resolve() for p in bins}
    assert empty.resolve() not in {p.resolve() for p in bins}


def test_ensure_nvidia_dll_search_path_prepends_process_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = tmp_path / "site"
    bin_dir = site / "nvidia" / "cudnn" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "cudnn64_9.dll").write_bytes(b"x")

    monkeypatch.setattr(ndp, "discover_nvidia_bin_dirs", lambda: [bin_dir])
    monkeypatch.setenv("PATH", "C:\\Windows\\System32")

    found = ndp.ensure_nvidia_dll_search_path()
    assert found == [bin_dir]
    path = os.environ["PATH"]
    assert path.startswith(str(bin_dir))
    assert "C:\\Windows\\System32" in path

    # Second call is idempotent for PATH mutation flag
    again = ndp.ensure_nvidia_dll_search_path()
    assert again == [bin_dir]
