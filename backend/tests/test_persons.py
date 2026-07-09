import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from unittest.mock import patch

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session, get_engine, get_session, init_db
from face_gallery.main import create_app
from face_gallery.services.clusterer import cluster_library_faces
from face_gallery.services.person_name_matching import match_clusters_to_persons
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


def test_delete_person_removes_row_and_unassigns_faces(test_db):
    lid = _insert_library(test_db)
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face_cluster(lid, [base])

    session = get_session()
    try:
        assert cluster_library_faces(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
    finally:
        session.close()

    client = _client()
    r = client.delete(f"/persons/{person_id}")
    assert r.status_code == 204

    engine = get_engine()
    with engine.begin() as conn:
        person_count = conn.execute(
            text("SELECT COUNT(*) FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        unassigned_faces = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM faces f
                JOIN photos p ON p.id = f.photo_id
                WHERE p.library_id = :lid AND f.person_id IS NULL
                """
            ),
            {"lid": lid},
        ).scalar_one()
    assert person_count == 0
    assert unassigned_faces == 1


def test_delete_person_not_found(test_db):
    _insert_library(test_db)
    client = _client()
    r = client.delete("/persons/99999")
    assert r.status_code == 404


def test_match_clusters_to_persons_maps_ids():
    old_persons = [
        (101, "Alice", np.array([1.0, 0.0, 0.0], dtype=np.float32)),
        (102, "Bob", np.array([0.0, 1.0, 0.0], dtype=np.float32)),
    ]
    old_centroids = np.stack([p[2] for p in old_persons])
    new_centroids = np.array(
        [
            [0.99, 0.1, 0.0],
            [0.1, 0.99, 0.0],
        ],
        dtype=np.float32,
    )
    for row in (old_centroids, new_centroids):
        row /= np.linalg.norm(row, axis=1, keepdims=True)

    matched = match_clusters_to_persons(old_persons, new_centroids, 0.85)
    assert matched[0] == 101
    assert matched[1] == 102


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
        row = session.execute(
            text("SELECT id, display_name FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).fetchone()
    finally:
        session.close()

    assert row is not None
    assert row[0] == person_id
    assert row[1] == "Alice"
