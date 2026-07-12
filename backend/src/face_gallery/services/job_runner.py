from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from face_gallery.config import get_settings
from face_gallery.db.connection import get_engine, get_session
from face_gallery.db.retry import run_with_retry
from face_gallery.services.clusterer import (
    cluster_library_faces,
    cluster_library_faces_incremental,
)
from face_gallery.services.indexer import JobPaused, index_library
from face_gallery.ml.insightface_app import warmup

_UPDATE_SQL = text(
    """
    UPDATE jobs SET status = :st, progress = :pr, message = :msg,
    updated_at = datetime('now') WHERE id = :jid
    """
)


def _update_job(job_id: int, status: str, progress: float, message: str | None) -> None:
    """Separate connection so scan session does not block progress writes."""
    engine = get_engine()
    msg = message[:500] if message else message

    def _write() -> None:
        with engine.begin() as conn:
            conn.execute(
                _UPDATE_SQL,
                {"st": status, "pr": progress, "msg": msg, "jid": job_id},
            )

    run_with_retry(_write)


def pause_requested(job_id: int) -> bool:
    engine = get_engine()

    def _read() -> bool:
        with engine.begin() as conn:
            row = conn.execute(
                text("SELECT pause_requested FROM jobs WHERE id = :jid"),
                {"jid": job_id},
            ).fetchone()
        return bool(row and row[0])

    return run_with_retry(_read)


def _clear_pause_requested(job_id: int) -> None:
    engine = get_engine()

    def _write() -> None:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE jobs SET pause_requested = 0, updated_at = datetime('now')
                    WHERE id = :jid
                    """
                ),
                {"jid": job_id},
            )

    run_with_retry(_write)


def _apply_pause(job_id: int, progress: float) -> None:
    pct = int(progress * 100)
    _update_job(job_id, "paused", progress, f"Processed {pct}%")
    _clear_pause_requested(job_id)


def _run_scan(job_id: int, library_id: int, root_path: str, *, force: bool = False) -> None:
    last_progress = 0.05
    try:
        _update_job(job_id, "indexing", 0.02, "Loading face models…")
        warmup()

        def on_progress(p: float, msg: str) -> None:
            nonlocal last_progress
            last_progress = min(0.85, p)
            _update_job(job_id, "indexing", last_progress, msg)

        session = get_session()
        try:
            if force:
                _update_job(job_id, "indexing", 0.04, "Re-processing all images…")
            _update_job(job_id, "indexing", 0.05, "Scanning images…")
            last_progress = 0.05
            total, _faces_new, skipped, indexed = index_library(
                session,
                library_id,
                Path(root_path),
                on_progress=on_progress,
                force=force,
                should_pause=lambda: pause_requested(job_id),
            )
        except JobPaused:
            _apply_pause(job_id, last_progress)
            return
        finally:
            session.close()

        settings = get_settings()
        mode = settings.cluster_mode
        _update_job(job_id, "clustering", 0.9, f"Clustering faces ({mode})…")
        session = get_session()
        try:
            if mode == "full":
                n = cluster_library_faces(session, library_id)
            else:
                n = cluster_library_faces_incremental(session, library_id)
            face_total = session.execute(
                text(
                    """
                    SELECT COUNT(*) FROM faces f
                    JOIN photos p ON p.id = f.photo_id
                    WHERE p.library_id = :lid
                    """
                ),
                {"lid": library_id},
            ).scalar_one()
        finally:
            session.close()

        summary = (
            f"Complete. {n} persons from {face_total} faces "
            f"({indexed} photos indexed, {skipped} skipped, {total} total)."
        )
        _update_job(job_id, "done", 1.0, summary)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}" if str(exc) else f"{type(exc).__name__}"
        try:
            _update_job(job_id, "failed", 0.0, err[:500])
        except Exception:
            pass


def run_queued_job(
    job_id: int, library_id: int, root_path: str, *, force: bool = False
) -> None:
    """Run one scan job synchronously (queue worker only)."""
    _run_scan(job_id, library_id, root_path, force=force)
