from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from face_gallery.config import get_settings
from face_gallery.ml.insightface_app import get_face_app


@dataclass
class DetectedFace:
    bbox_x: float
    bbox_y: float
    bbox_w: float
    bbox_h: float
    det_score: float
    embedding: np.ndarray


@dataclass
class PreparedImage:
    path: Path
    original_bgr: np.ndarray | None
    resized_bgr: np.ndarray | None
    width: int
    height: int
    error: str | None = None


def _resize_long_edge(img: np.ndarray, long_edge: int) -> np.ndarray:
    h, w = img.shape[:2]
    m = max(h, w)
    if m <= long_edge:
        return img
    scale = long_edge / m
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def _scalar_float(value: object, default: float = 0.0) -> float:
    if value is None:
        return default
    arr = np.asarray(value, dtype=np.float64).reshape(-1)
    return float(arr[0]) if arr.size else default


def _get_embedding(face: object) -> np.ndarray | None:
    emb = getattr(face, "normed_embedding", None)
    if emb is None:
        emb = getattr(face, "embedding", None)
    if emb is None:
        return None
    emb = np.asarray(emb, dtype=np.float32).reshape(-1)
    if emb.size == 0:
        return None
    norm = float(np.linalg.norm(emb))
    if norm > 0:
        emb = emb / norm
    return emb


def prepare_image(path: Path, long_edge: int) -> PreparedImage:
    """Decode and resize an image for detection. Never raises — errors go in ``error``."""
    try:
        original = cv2.imread(str(path))
        if original is None:
            return PreparedImage(
                path=path,
                original_bgr=None,
                resized_bgr=None,
                width=0,
                height=0,
                error="unreadable",
            )
        h0, w0 = original.shape[:2]
        resized = _resize_long_edge(original, long_edge)
        return PreparedImage(
            path=path,
            original_bgr=original,
            resized_bgr=resized,
            width=w0,
            height=h0,
            error=None,
        )
    except Exception as exc:  # noqa: BLE001
        return PreparedImage(
            path=path,
            original_bgr=None,
            resized_bgr=None,
            width=0,
            height=0,
            error=str(exc) or type(exc).__name__,
        )


def infer_faces(prepared: PreparedImage) -> list[DetectedFace]:
    """Run InsightFace on a prepared image. Maps bboxes back to original coords."""
    if prepared.error or prepared.resized_bgr is None:
        return []
    img = prepared.resized_bgr
    rh, rw = img.shape[:2]
    inv_scale = prepared.width / rw if rw else 1.0
    faces = get_face_app().get(img)
    out: list[DetectedFace] = []
    for f in faces:
        emb = _get_embedding(f)
        if emb is None:
            continue
        bbox = np.asarray(f.bbox, dtype=np.float64).reshape(-1)
        if bbox.size < 4:
            continue
        x1, y1, x2, y2 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        x1, y1, x2, y2 = (x1 * inv_scale, y1 * inv_scale, x2 * inv_scale, y2 * inv_scale)
        out.append(
            DetectedFace(
                bbox_x=x1,
                bbox_y=y1,
                bbox_w=x2 - x1,
                bbox_h=y2 - y1,
                det_score=_scalar_float(getattr(f, "det_score", 0.0)),
                embedding=emb,
            )
        )
    return out


def detect_faces(
    image_path: Path,
) -> tuple[list[DetectedFace], int, int, np.ndarray | None]:
    """Detect faces and return (faces, width, height, original_bgr).

    ``original_bgr`` is the full-resolution image used for thumbnail crops so
    callers can avoid a second disk read. Detection itself runs on a resized copy.
    """
    settings = get_settings()
    prepared = prepare_image(image_path, settings.scan_resize_long_edge)
    if prepared.error or prepared.original_bgr is None:
        return [], 0, 0, None
    faces = infer_faces(prepared)
    return faces, prepared.width, prepared.height, prepared.original_bgr
