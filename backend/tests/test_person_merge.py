import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from unittest.mock import patch

from face_gallery.config import get_settings
from face_gallery.db.connection import get_engine, get_session, init_db
from face_gallery.main import create_app
from face_gallery.services.clusterer import cluster_library_faces
from face_gallery.services.person_merge import resolve_merged_display_name
from face_gallery.services.thumbnail import embedding_to_blob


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


def _client():
    with patch("face_gallery.main.ensure_models"):
        return TestClient(create_app())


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


def _insert_face_cluster(
    library_id: int,
    embeddings: list[np.ndarray],
    *,
    path: str,
) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO photos (library_id, path, mtime, size, face_count) "
                "VALUES (:lid, :path, 1.0, 100, :fc)"
            ),
            {"lid": library_id, "path": path, "fc": len(embeddings)},
        )
        photo_id = conn.execute(text("SELECT id FROM photos ORDER BY id DESC LIMIT 1")).scalar_one()
        for idx, emb in enumerate(embeddings):
            conn.execute(
                text(
                    """
                    INSERT INTO faces (
                        photo_id, face_index, bbox_x, bbox_y, bbox_w, bbox_h,
                        det_score, embedding
                    ) VALUES (:pid, :fi, 0, 0, 1, 1, 0.99, :emb)
                    """
                ),
                {"pid": photo_id, "fi": idx, "emb": embedding_to_blob(emb)},
            )


def test_resolve_merged_display_name_prefers_target():
    assert resolve_merged_display_name("Alice", "Bob") == "Alice"
    assert resolve_merged_display_name(None, "Bob") == "Bob"
    assert resolve_merged_display_name("  ", "Bob") == "Bob"
    assert resolve_merged_display_name(None, None) is None


def test_merge_persons_combines_faces_and_deletes_source(test_db):
    lid = _insert_library(test_db)
    emb_a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    emb_b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    _insert_face_cluster(lid, [emb_a], path="a.jpg")
    _insert_face_cluster(lid, [emb_b], path="b.jpg")

    session = get_session()
    try:
        assert cluster_library_faces(session, lid) == 2
        rows = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid ORDER BY id"),
            {"lid": lid},
        ).fetchall()
        source_id, target_id = int(rows[0][0]), int(rows[1][0])
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Target", "pid": target_id},
        )
        session.commit()
    finally:
        session.close()

    client = _client()
    r = client.post(
        "/persons/merge",
        json={"source_person_id": source_id, "target_person_id": target_id},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == target_id
    assert body["display_name"] == "Target"
    assert body["face_count"] == 2
    assert body["photo_count"] == 2

    engine = get_engine()
    with engine.begin() as conn:
        person_count = conn.execute(
            text("SELECT COUNT(*) FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        faces_on_target = conn.execute(
            text("SELECT COUNT(*) FROM faces WHERE person_id = :pid"),
            {"pid": target_id},
        ).scalar_one()
    assert person_count == 1
    assert faces_on_target == 2


def test_merge_persons_rejects_same_library_mismatch(test_db):
    lid = _insert_library(test_db)
    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face_cluster(lid, [emb], path="a.jpg")

    session = get_session()
    try:
        cluster_library_faces(session, lid)
        pid = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
    finally:
        session.close()

    client = _client()
    r = client.post(
        "/persons/merge",
        json={"source_person_id": pid, "target_person_id": pid},
    )
    assert r.status_code == 400
