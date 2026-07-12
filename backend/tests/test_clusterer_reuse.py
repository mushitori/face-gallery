import numpy as np
import pytest
from sqlalchemy import text

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session, get_engine, get_session, init_db
from face_gallery.services.clusterer import cluster_library_faces
from face_gallery.services.embedder import DetectedFace, PreparedImage
from face_gallery.services.indexer import index_library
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
    path: str = "a.jpg",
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


def test_match_clusters_to_persons_greedy_one_to_one():
    old_persons = [
        (1, "Alice", np.array([1.0, 0.0, 0.0], dtype=np.float32)),
        (2, "Bob", np.array([0.0, 1.0, 0.0], dtype=np.float32)),
    ]
    old_centroids = np.stack([p[2] for p in old_persons])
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

    matched = match_clusters_to_persons(old_persons, new_centroids, 0.85)
    assert matched[0] == 1
    assert matched[1] == 2
    assert 2 not in matched


def test_match_clusters_to_persons_prefers_named_on_merge_tie():
    def norm(v: list[float]) -> np.ndarray:
        arr = np.array(v, dtype=np.float32)
        return arr / np.linalg.norm(arr)

    shared = norm([1.0, 0.0, 0.0])
    old_persons = [
        (10, None, shared.copy()),
        (20, "Alice", shared.copy()),
    ]
    new_centroids = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
    matched = match_clusters_to_persons(old_persons, new_centroids, 0.85)
    assert matched[0] == 20


def test_clusterer_preserves_display_name_and_person_id_on_rescan(test_db):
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


def test_clusterer_deletes_orphan_person(test_db):
    lid = _insert_library(test_db)
    emb_a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    emb_b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    _insert_face_cluster(lid, [emb_a], path="a.jpg")
    _insert_face_cluster(lid, [emb_b], path="b.jpg")

    session = get_session()
    try:
        assert cluster_library_faces(session, lid) == 2
        persons = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid ORDER BY id"),
            {"lid": lid},
        ).fetchall()
        assert len(persons) == 2
        keep_id = int(persons[0][0])

        session.execute(text("DELETE FROM faces WHERE photo_id IN (SELECT id FROM photos WHERE path = 'b.jpg')"))
        session.execute(text("DELETE FROM photos WHERE library_id = :lid AND path = 'b.jpg'"), {"lid": lid})
        commit_session(session)

        assert cluster_library_faces(session, lid) == 1
        remaining = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).fetchall()
    finally:
        session.close()

    assert len(remaining) == 1
    assert int(remaining[0][0]) == keep_id


def test_force_rescan_preserves_person_name(test_db, monkeypatch):
    lid = _insert_library(test_db)
    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    photo = test_db / "a.jpg"
    photo.write_bytes(b"fake")
    _insert_face_cluster(lid, [emb], path="a.jpg")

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

        monkeypatch.setattr(
            "face_gallery.services.scan_pipeline.prepare_image",
            lambda path, long_edge: PreparedImage(
                path=path,
                original_bgr=np.zeros((100, 100, 3), dtype=np.uint8),
                resized_bgr=np.zeros((100, 100, 3), dtype=np.uint8),
                width=100,
                height=100,
                error=None,
            ),
        )
        monkeypatch.setattr(
            "face_gallery.services.scan_pipeline.infer_faces",
            lambda _prepared: [
                DetectedFace(
                    0.0,
                    0.0,
                    1.0,
                    1.0,
                    0.99,
                    np.array([1.0, 0.0, 0.0], dtype=np.float32),
                )
            ],
        )
        index_library(session, lid, test_db, force=True)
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
