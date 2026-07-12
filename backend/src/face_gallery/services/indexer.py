from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session
from face_gallery.services.scan_pipeline import InferResult, ScanPipeline, WorkItem
from face_gallery.services.thumbnail import embedding_to_blob, face_thumbnail_bytes

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PROGRESS_INTERVAL_SEC = 0.75
PROGRESS_EVERY_N_SKIPS = 25


class JobPaused(Exception):
    """Raised when indexing should stop because the user requested a pause."""


def iter_image_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
            files.append(p)
    return files


def _rel_path(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _should_report_progress(
    idx: int,
    total: int,
    last_ts: float,
    *,
    force: bool = False,
) -> bool:
    if force or idx == 0 or idx >= total - 1:
        return True
    if idx % PROGRESS_EVERY_N_SKIPS == 0:
        return True
    return (time.monotonic() - last_ts) >= PROGRESS_INTERVAL_SEC


def _upsert_photo_row(
    session: Session,
    library_id: int,
    rel: str,
    stat,
    row,
) -> int:
    if row:
        photo_id = row[0]
        session.execute(text("DELETE FROM faces WHERE photo_id = :pid"), {"pid": photo_id})
        session.execute(
            text(
                """
                UPDATE photos SET mtime = :m, size = :s, processed_at = datetime('now')
                WHERE id = :id
                """
            ),
            {"m": stat.st_mtime, "s": stat.st_size, "id": photo_id},
        )
        return int(photo_id)
    session.execute(
        text(
            """
            INSERT INTO photos (library_id, path, mtime, size)
            VALUES (:lid, :path, :m, :s)
            """
        ),
        {"lid": library_id, "path": rel, "m": stat.st_mtime, "s": stat.st_size},
    )
    return int(session.execute(text("SELECT last_insert_rowid()")).scalar_one())


def _prune_removed_photos(session: Session, library_id: int, disk_paths: set[str]) -> int:
    """Remove DB photo rows whose files no longer exist on disk."""
    rows = session.execute(
        text("SELECT id, path FROM photos WHERE library_id = :lid"),
        {"lid": library_id},
    ).fetchall()
    orphan_ids = [int(r[0]) for r in rows if r[1] not in disk_paths]
    for pid in orphan_ids:
        session.execute(text("DELETE FROM photos WHERE id = :pid"), {"pid": pid})
    if orphan_ids:
        commit_session(session)
    return len(orphan_ids)


def _persist_error(
    session: Session,
    *,
    photo_id: int,
    rel: str,
    file_index: int,
    total: int,
    error: str,
    on_progress: Callable[[float, str], None] | None,
    last_progress_ts: float,
) -> float:
    session.execute(
        text("UPDATE photos SET face_count = 0, width = 0, height = 0 WHERE id = :id"),
        {"id": photo_id},
    )
    commit_session(session)
    if on_progress and total:
        on_progress((file_index + 1) / total * 0.85, f"Error {rel}: {error}")
        return time.monotonic()
    return last_progress_ts


def _persist_detect_result(
    session: Session,
    result: InferResult,
    *,
    total: int,
    on_progress: Callable[[float, str], None] | None,
    last_progress_ts: float,
) -> tuple[int, float]:
    """Write faces for one infer result. Returns (faces_added, updated last_progress_ts)."""
    if result.error:
        logger.error("detect failed for %s: %s", result.path, result.error)
        ts = _persist_error(
            session,
            photo_id=result.photo_id,
            rel=result.rel,
            file_index=result.file_index,
            total=total,
            error=result.error,
            on_progress=on_progress,
            last_progress_ts=last_progress_ts,
        )
        return 0, ts

    faces = result.faces
    original_bgr = result.original_bgr
    for fi, face in enumerate(faces):
        thumb = (
            face_thumbnail_bytes(original_bgr, face)
            if original_bgr is not None
            else b""
        )
        session.execute(
            text(
                """
                INSERT INTO faces (
                    photo_id, face_index, bbox_x, bbox_y, bbox_w, bbox_h,
                    det_score, embedding, face_thumbnail
                ) VALUES (
                    :pid, :fi, :bx, :by, :bw, :bh, :ds, :emb, :thumb
                )
                """
            ),
            {
                "pid": result.photo_id,
                "fi": fi,
                "bx": face.bbox_x,
                "by": face.bbox_y,
                "bw": face.bbox_w,
                "bh": face.bbox_h,
                "ds": face.det_score,
                "emb": embedding_to_blob(face.embedding),
                "thumb": thumb,
            },
        )

    session.execute(
        text(
            """
            UPDATE photos SET face_count = :fc, width = :w, height = :h,
            processed_at = datetime('now') WHERE id = :id
            """
        ),
        {
            "fc": len(faces),
            "w": result.width,
            "h": result.height,
            "id": result.photo_id,
        },
    )
    commit_session(session)

    ts = last_progress_ts
    if on_progress and total and _should_report_progress(
        result.file_index, total, last_progress_ts, force=True
    ):
        on_progress(
            (result.file_index + 1) / total * 0.85,
            f"Indexed {result.rel} ({len(faces)} faces)",
        )
        ts = time.monotonic()
    return len(faces), ts


def index_library(
    session: Session,
    library_id: int,
    root_path: Path,
    on_progress: Callable[[float, str], None] | None = None,
    *,
    force: bool = False,
    should_pause: Callable[[], bool] | None = None,
) -> tuple[int, int, int, int]:
    """Returns (total_files, faces_indexed, files_skipped, files_indexed)."""
    root_path = root_path.resolve()
    files = iter_image_files(root_path)
    total = len(files)
    disk_paths = {_rel_path(root_path, file_path) for file_path in files}
    processed_faces = 0
    files_skipped = 0
    files_indexed = 0
    last_progress_ts = 0.0
    pause_requested = False

    settings = get_settings()
    queue_size = max(1, int(settings.scan_pipeline_queue_size))
    pipeline = ScanPipeline(
        queue_size=queue_size,
        long_edge=settings.scan_resize_long_edge,
    )
    pipeline.start()
    in_flight = 0

    def _consume_one() -> None:
        nonlocal processed_faces, files_indexed, last_progress_ts, in_flight
        result = pipeline.get_result()
        in_flight -= 1
        added, last_progress_ts = _persist_detect_result(
            session,
            result,
            total=total,
            on_progress=on_progress,
            last_progress_ts=last_progress_ts,
        )
        if result.error is None:
            files_indexed += 1
            processed_faces += added

    try:
        for idx, file_path in enumerate(files):
            if should_pause and should_pause():
                pause_requested = True
                break

            rel = _rel_path(root_path, file_path)
            stat = file_path.stat()
            row = session.execute(
                text(
                    """
                    SELECT id, mtime, size, face_count FROM photos
                    WHERE library_id = :lid AND path = :path
                    """
                ),
                {"lid": library_id, "path": rel},
            ).fetchone()

            if (
                not force
                and row
                and row[1] == stat.st_mtime
                and row[2] == stat.st_size
                and int(row[3] or 0) > 0
            ):
                commit_session(session)
                if on_progress and total and _should_report_progress(
                    idx, total, last_progress_ts
                ):
                    on_progress((idx + 1) / total * 0.85, f"Skipped {rel}")
                    last_progress_ts = time.monotonic()
                files_skipped += 1
                continue

            photo_id = _upsert_photo_row(session, library_id, rel, stat, row)
            commit_session(session)

            while in_flight >= queue_size:
                _consume_one()

            pipeline.submit(
                WorkItem(
                    photo_id=photo_id,
                    path=file_path,
                    rel=rel,
                    file_index=idx,
                )
            )
            in_flight += 1

        while in_flight > 0:
            _consume_one()

        if pause_requested:
            raise JobPaused()

        pruned = _prune_removed_photos(session, library_id, disk_paths)
        if pruned and on_progress:
            on_progress(min(0.85, 0.84), f"Removed {pruned} deleted file(s) from library")

        session.execute(
            text("UPDATE libraries SET last_scan_at = datetime('now') WHERE id = :lid"),
            {"lid": library_id},
        )
        commit_session(session)
    finally:
        pipeline.shutdown()

    return total, processed_faces, files_skipped, files_indexed
