from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from face_gallery.services.embedder import DetectedFace, PreparedImage, infer_faces, prepare_image

logger = logging.getLogger(__name__)

_SHUTDOWN_JOIN_TIMEOUT_SEC = 30.0


@dataclass(frozen=True)
class WorkItem:
    photo_id: int
    path: Path
    rel: str
    file_index: int


@dataclass
class InferResult:
    path: Path
    photo_id: int
    rel: str
    file_index: int
    faces: list[DetectedFace]
    width: int
    height: int
    original_bgr: np.ndarray | None
    error: str | None = None


class ScanPipeline:
    """Decode/resize on a prep thread while InsightFace runs on an infer thread."""

    def __init__(self, *, queue_size: int, long_edge: int) -> None:
        if queue_size < 1:
            raise ValueError("queue_size must be >= 1")
        self._queue_size = queue_size
        self._long_edge = long_edge
        self._prep_q: queue.Queue[WorkItem | None] = queue.Queue(maxsize=queue_size)
        self._infer_q: queue.Queue[tuple[WorkItem, PreparedImage] | None] = queue.Queue(
            maxsize=queue_size
        )
        self._result_q: queue.Queue[InferResult] = queue.Queue(maxsize=queue_size)
        self._prep_thread: threading.Thread | None = None
        self._infer_thread: threading.Thread | None = None
        self._started = False

    @property
    def queue_size(self) -> int:
        return self._queue_size

    def start(self) -> None:
        if self._started:
            return
        self._prep_thread = threading.Thread(
            target=self._prep_loop,
            name="scan-prep",
            daemon=True,
        )
        self._infer_thread = threading.Thread(
            target=self._infer_loop,
            name="scan-infer",
            daemon=True,
        )
        self._prep_thread.start()
        self._infer_thread.start()
        self._started = True

    def submit(self, item: WorkItem) -> None:
        if not self._started:
            raise RuntimeError("ScanPipeline not started")
        self._prep_q.put(item)

    def get_result(self, timeout: float | None = None) -> InferResult:
        return self._result_q.get(timeout=timeout)

    def shutdown(self) -> None:
        if not self._started:
            return
        try:
            self._prep_q.put(None)
        except Exception:  # noqa: BLE001
            logger.exception("scan_pipeline: failed to enqueue shutdown sentinel")
        for thread in (self._prep_thread, self._infer_thread):
            if thread is None:
                continue
            thread.join(timeout=_SHUTDOWN_JOIN_TIMEOUT_SEC)
            if thread.is_alive():
                logger.warning("scan_pipeline: %s did not exit within timeout", thread.name)
        self._started = False

    def _prep_loop(self) -> None:
        while True:
            item = self._prep_q.get()
            if item is None:
                self._infer_q.put(None)
                return
            prepared = prepare_image(item.path, self._long_edge)
            self._infer_q.put((item, prepared))

    def _infer_loop(self) -> None:
        while True:
            payload = self._infer_q.get()
            if payload is None:
                return
            item, prepared = payload
            error = prepared.error
            faces: list[DetectedFace] = []
            try:
                if error is None:
                    faces = infer_faces(prepared)
            except Exception as exc:  # noqa: BLE001
                logger.exception("scan_pipeline: infer failed for %s", item.path)
                error = str(exc) or type(exc).__name__
                faces = []
            self._result_q.put(
                InferResult(
                    path=item.path,
                    photo_id=item.photo_id,
                    rel=item.rel,
                    file_index=item.file_index,
                    faces=faces,
                    width=prepared.width,
                    height=prepared.height,
                    original_bgr=prepared.original_bgr if error is None else None,
                    error=error,
                )
            )
