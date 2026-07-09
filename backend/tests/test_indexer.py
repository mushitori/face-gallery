import pytest
from sqlalchemy import text

from face_gallery.config import get_settings
from face_gallery.db.connection import get_engine, get_session, init_db
from face_gallery.services.indexer import index_library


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


def test_index_library_prunes_deleted_files(test_db, monkeypatch):
    lid = _insert_library(test_db)
    _insert_photo(lid, "gone1.jpg")
    _insert_photo(lid, "gone2.jpg")
    _insert_photo(lid, "kept.jpg")

    kept = test_db / "kept.jpg"
    kept.write_bytes(b"fake")

    session = get_session()
    try:
        monkeypatch.setattr(
            "face_gallery.services.indexer.detect_faces",
            lambda _path: ([], 0, 0, None),
        )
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
