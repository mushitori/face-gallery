from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from face_gallery.services.embedder import PreparedImage, detect_faces, prepare_image
from face_gallery.services.scan_pipeline import InferResult, ScanPipeline, WorkItem


def test_prepare_image_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "nope.jpg"
    prepared = prepare_image(missing, long_edge=512)
    assert prepared.error == "unreadable"
    assert prepared.original_bgr is None
    assert prepared.resized_bgr is None
    assert prepared.width == 0
    assert prepared.height == 0


def test_detect_faces_wrapper_with_mocked_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    img_path = tmp_path / "blank.png"
    # Minimal valid PNG via numpy + cv2
    import cv2

    cv2.imwrite(str(img_path), np.zeros((32, 32, 3), dtype=np.uint8))

    fake_app = MagicMock()
    fake_app.get.return_value = []
    monkeypatch.setattr(
        "face_gallery.services.embedder.get_face_app",
        lambda: fake_app,
    )

    faces, w, h, original = detect_faces(img_path)
    assert faces == []
    assert w == 32
    assert h == 32
    assert original is not None
    fake_app.get.assert_called_once()


def test_scan_pipeline_preserves_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_prepare(path: Path, long_edge: int) -> PreparedImage:
        return PreparedImage(
            path=path,
            original_bgr=np.zeros((4, 4, 3), dtype=np.uint8),
            resized_bgr=np.zeros((4, 4, 3), dtype=np.uint8),
            width=4,
            height=4,
            error=None,
        )

    def fake_infer(prepared: PreparedImage) -> list:
        return []

    monkeypatch.setattr("face_gallery.services.scan_pipeline.prepare_image", fake_prepare)
    monkeypatch.setattr("face_gallery.services.scan_pipeline.infer_faces", fake_infer)

    pipeline = ScanPipeline(queue_size=2, long_edge=64)
    pipeline.start()
    try:
        paths = [tmp_path / f"{i}.jpg" for i in range(3)]
        for i, path in enumerate(paths):
            path.write_bytes(b"x")
            pipeline.submit(
                WorkItem(photo_id=i + 1, path=path, rel=path.name, file_index=i)
            )
        results = [pipeline.get_result(timeout=5.0) for _ in range(3)]
    finally:
        pipeline.shutdown()

    assert [r.file_index for r in results] == [0, 1, 2]
    assert [r.photo_id for r in results] == [1, 2, 3]
    assert all(r.error is None for r in results)


def test_scan_pipeline_prep_failure_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_prepare(path: Path, long_edge: int) -> PreparedImage:
        return PreparedImage(
            path=path,
            original_bgr=None,
            resized_bgr=None,
            width=0,
            height=0,
            error="boom",
        )

    monkeypatch.setattr("face_gallery.services.scan_pipeline.prepare_image", fake_prepare)
    monkeypatch.setattr(
        "face_gallery.services.scan_pipeline.infer_faces",
        lambda _prepared: (_ for _ in ()).throw(AssertionError("should not infer")),
    )

    pipeline = ScanPipeline(queue_size=2, long_edge=64)
    pipeline.start()
    try:
        path = tmp_path / "bad.jpg"
        path.write_bytes(b"x")
        pipeline.submit(WorkItem(photo_id=9, path=path, rel="bad.jpg", file_index=0))
        result = pipeline.get_result(timeout=5.0)
    finally:
        pipeline.shutdown()

    assert isinstance(result, InferResult)
    assert result.error == "boom"
    assert result.faces == []
    assert result.photo_id == 9
