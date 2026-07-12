import time

import numpy as np
import pytest
from sqlalchemy import text

from face_gallery.config import get_settings
from face_gallery.db.connection import get_engine, get_session, init_db
from face_gallery.services.embedder import DetectedFace, PreparedImage
from face_gallery.services.indexer import JobPaused, index_library


@pytest.fixture
def test_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    lib_dir = tmp_path / "photos"
    lib_dir.mkdir()
    monkeypatch.setenv("FACE_GALLERY_DB_PATH", str(db_file))
    get_settings.cache_clear()
    init_db()
    yield lib_dir
    get_settings.cache_clear()


def _insert_library(lib_dir) -> int:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO libraries (root_path) VALUES (:p)"),
            {"p": str(lib_dir)},
        )
        row = conn.execute(text("SELECT id FROM libraries LIMIT 1")).fetchone()
    assert row
    return int(row[0])


def _insert_photo(library_id: int, path: str) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO photos (library_id, path, mtime, size, face_count) "
                "VALUES (:lid, :path, 1.0, 100, 1)"
            ),
            {"lid": library_id, "path": path},
        )


def _patch_empty_detect(monkeypatch) -> None:
    def fake_prepare(path, long_edge: int) -> PreparedImage:
        return PreparedImage(
            path=path,
            original_bgr=None,
            resized_bgr=None,
            width=0,
            height=0,
            error=None,
        )

    monkeypatch.setattr(
        "face_gallery.services.scan_pipeline.prepare_image",
        fake_prepare,
    )
    monkeypatch.setattr(
        "face_gallery.services.scan_pipeline.infer_faces",
        lambda _prepared: [],
    )


def test_index_library_prunes_deleted_files(test_db, monkeypatch):
    lid = _insert_library(test_db)
    _insert_photo(lid, "gone1.jpg")
    _insert_photo(lid, "gone2.jpg")
    _insert_photo(lid, "kept.jpg")

    kept = test_db / "kept.jpg"
    kept.write_bytes(b"fake")

    session = get_session()
    try:
        _patch_empty_detect(monkeypatch)
        total, *_rest = index_library(session, lid, test_db, force=True)
    finally:
        session.close()

    assert total == 1
    engine = get_engine()
    with engine.begin() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM photos WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        paths = [
            r[0]
            for r in conn.execute(
                text("SELECT path FROM photos WHERE library_id = :lid"),
                {"lid": lid},
            ).fetchall()
        ]
    assert count == 1
    assert paths == ["kept.jpg"]


def test_index_library_pause_drains_in_flight(test_db, monkeypatch):
    lid = _insert_library(test_db)
    photos = []
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        p = test_db / name
        p.write_bytes(b"fake")
        photos.append(p)

    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    face = DetectedFace(0.0, 0.0, 1.0, 1.0, 0.99, emb)
    call_count = {"n": 0}

    def fake_prepare(path, long_edge: int) -> PreparedImage:
        return PreparedImage(
            path=path,
            original_bgr=np.zeros((8, 8, 3), dtype=np.uint8),
            resized_bgr=np.zeros((8, 8, 3), dtype=np.uint8),
            width=8,
            height=8,
            error=None,
        )

    def fake_infer(prepared: PreparedImage) -> list[DetectedFace]:
        call_count["n"] += 1
        # Slow first infer so pause can fire after first upsert/submit
        if call_count["n"] == 1:
            time.sleep(0.15)
        return [face]

    monkeypatch.setattr(
        "face_gallery.services.scan_pipeline.prepare_image",
        fake_prepare,
    )
    monkeypatch.setattr(
        "face_gallery.services.scan_pipeline.infer_faces",
        fake_infer,
    )

    seen = {"n": 0}

    def should_pause() -> bool:
        # Pause after the first photo has been submitted (second check)
        seen["n"] += 1
        return seen["n"] > 1

    session = get_session()
    try:
        with pytest.raises(JobPaused):
            index_library(
                session,
                lid,
                test_db,
                force=True,
                should_pause=should_pause,
            )
        face_count = session.execute(
            text(
                """
                SELECT COALESCE(SUM(face_count), 0) FROM photos
                WHERE library_id = :lid
                """
            ),
            {"lid": lid},
        ).scalar_one()
        # At least the in-flight photo(s) submitted before pause should be drained
        assert int(face_count) >= 1
    finally:
        session.close()
