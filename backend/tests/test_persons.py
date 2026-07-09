import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from unittest.mock import patch

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session, get_engine, get_session, init_db
from face_gallery.main import create_app
from face_gallery.services.clusterer import cluster_library_faces
from face_gallery.services.person_name_matching import match_display_names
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


def _insert_person(library_id: int, *, display_name: str | None = None) -> int:
    centroid = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO persons (library_id, display_name, face_count, centroid)
                VALUES (:lid, :name, 1, :centroid)
                """
            ),
            {
                "lid": library_id,
                "name": display_name,
                "centroid": embedding_to_blob(centroid),
            },
        )
        row = conn.execute(text("SELECT id FROM persons ORDER BY id DESC LIMIT 1")).fetchone()
    assert row
    return int(row[0])


def _insert_face_cluster(library_id: int, embeddings: list[np.ndarray]) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO photos (library_id, path, mtime, size, face_count) "
                "VALUES (:lid, 'a.jpg', 1.0, 100, :fc)"
            ),
            {"lid": library_id, "fc": len(embeddings)},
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


def test_patch_person_sets_and_clears_name(test_db):
    lid = _insert_library(test_db)
    pid = _insert_person(lid)
    client = _client()

    r = client.patch(f"/persons/{pid}", json={"display_name": "  Alice  "})
    assert r.status_code == 200
    body = r.json()
    assert body["display_name"] == "Alice"
    assert body["id"] == pid

    r = client.patch(f"/persons/{pid}", json={"display_name": "   "})
    assert r.status_code == 200
    assert r.json()["display_name"] is None

    r = client.patch(f"/persons/{pid}", json={"display_name": None})
    assert r.status_code == 200
    assert r.json()["display_name"] is None


def test_patch_person_not_found(test_db):
    _insert_library(test_db)
    client = _client()
    r = client.patch("/persons/99999", json={"display_name": "Nobody"})
    assert r.status_code == 404


def test_match_display_names_greedy_one_to_one():
    old_names = ["Alice", "Bob"]
    old_centroids = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
        ],
        dtype=np.float32,
    )
    new_centroids = np.array(
        [
            [0.99, 0.1, 0.0],
            [0.1, 0.99, 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )
    for row in (old_centroids, new_centroids):
        row /= np.linalg.norm(row, axis=1, keepdims=True)

    matched = match_display_names(old_names, old_centroids, new_centroids, 0.85)
    assert matched[0] == "Alice"
    assert matched[1] == "Bob"
    assert 2 not in matched


def test_clusterer_preserves_display_name_on_rescan(test_db):
    lid = _insert_library(test_db)
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    near = np.array([0.99, 0.05, 0.0], dtype=np.float32)
    near /= np.linalg.norm(near)
    _insert_face_cluster(lid, [base, near])

    session = get_session()
    try:
        assert cluster_library_faces(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        assert cluster_library_faces(session, lid) == 1
        name = session.execute(
            text("SELECT display_name FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
    finally:
        session.close()

    assert name == "Alice"
