import numpy as np
import pytest
from sqlalchemy import text

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session, get_engine, get_session, init_db
from face_gallery.services.clusterer import (
    cluster_library_faces,
    cluster_library_faces_incremental,
)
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


def _insert_face(
    library_id: int,
    emb: np.ndarray,
    *,
    path: str,
    person_id: int | None = None,
) -> int:
    engine = get_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            text("SELECT id FROM photos WHERE library_id = :lid AND path = :path"),
            {"lid": library_id, "path": path},
        ).fetchone()
        if existing:
            photo_id = int(existing[0])
            conn.execute(
                text("UPDATE photos SET face_count = face_count + 1 WHERE id = :id"),
                {"id": photo_id},
            )
        else:
            conn.execute(
                text(
                    "INSERT INTO photos (library_id, path, mtime, size, face_count) "
                    "VALUES (:lid, :path, 1.0, 100, 1)"
                ),
                {"lid": library_id, "path": path},
            )
            photo_id = int(conn.execute(text("SELECT last_insert_rowid()")).scalar_one())
        face_index = conn.execute(
            text("SELECT COUNT(*) FROM faces WHERE photo_id = :pid"),
            {"pid": photo_id},
        ).scalar_one()
        conn.execute(
            text(
                """
                INSERT INTO faces (
                    photo_id, face_index, bbox_x, bbox_y, bbox_w, bbox_h,
                    det_score, embedding, person_id
                ) VALUES (:pid, :fi, 0, 0, 1, 1, 0.99, :emb, :person)
                """
            ),
            {
                "pid": photo_id,
                "fi": int(face_index),
                "emb": embedding_to_blob(emb),
                "person": person_id,
            },
        )
        return int(conn.execute(text("SELECT last_insert_rowid()")).scalar_one())


def test_incremental_assigns_near_face_keeps_name(test_db):
    lid = _insert_library(test_db)
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face(lid, base, path="a.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        near = np.array([0.99, 0.05, 0.0], dtype=np.float32)
        near /= np.linalg.norm(near)
        _insert_face(lid, near, path="b.jpg", person_id=None)

        assert cluster_library_faces_incremental(session, lid) == 1
        row = session.execute(
            text("SELECT id, display_name, face_count FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).fetchone()
        unassigned = session.execute(
            text(
                """
                SELECT COUNT(*) FROM faces f
                JOIN photos p ON p.id = f.photo_id
                WHERE p.library_id = :lid AND f.person_id IS NULL
                """
            ),
            {"lid": lid},
        ).scalar_one()
    finally:
        session.close()

    assert row is not None
    assert int(row[0]) == person_id
    assert row[1] == "Alice"
    assert int(row[2]) == 2
    assert int(unassigned) == 0


def test_incremental_creates_new_person_for_far_face(test_db):
    lid = _insert_library(test_db)
    emb_a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    emb_b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    _insert_face(lid, emb_a, path="a.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        _insert_face(lid, emb_b, path="b.jpg", person_id=None)
        assert cluster_library_faces_incremental(session, lid) == 2

        rows = session.execute(
            text(
                "SELECT id, display_name FROM persons WHERE library_id = :lid ORDER BY id"
            ),
            {"lid": lid},
        ).fetchall()
    finally:
        session.close()

    assert len(rows) == 2
    assert int(rows[0][0]) == person_id
    assert rows[0][1] == "Alice"
    assert rows[1][1] is None


def test_incremental_noop_when_no_unassigned_faces(test_db):
    lid = _insert_library(test_db)
    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face(lid, emb, path="a.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        before_face = session.execute(
            text("SELECT person_id FROM faces LIMIT 1")
        ).scalar_one()
        assert cluster_library_faces_incremental(session, lid) == 1
        after_face = session.execute(
            text("SELECT person_id FROM faces LIMIT 1")
        ).scalar_one()
        name = session.execute(
            text("SELECT display_name FROM persons WHERE id = :pid"),
            {"pid": person_id},
        ).scalar_one()
    finally:
        session.close()

    assert before_face == after_face == person_id
    assert name == "Alice"


def test_incremental_deletes_orphan_person(test_db):
    lid = _insert_library(test_db)
    emb_a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    emb_b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    _insert_face(lid, emb_a, path="a.jpg")
    _insert_face(lid, emb_b, path="b.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 2
        keep_id = session.execute(
            text(
                """
                SELECT f.person_id FROM faces f
                JOIN photos p ON p.id = f.photo_id
                WHERE p.path = 'a.jpg'
                """
            )
        ).scalar_one()

        session.execute(
            text("DELETE FROM faces WHERE photo_id IN (SELECT id FROM photos WHERE path = 'b.jpg')")
        )
        session.execute(
            text("DELETE FROM photos WHERE library_id = :lid AND path = 'b.jpg'"),
            {"lid": lid},
        )
        commit_session(session)

        assert cluster_library_faces_incremental(session, lid) == 1
        remaining = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).fetchall()
    finally:
        session.close()

    assert len(remaining) == 1
    assert int(remaining[0][0]) == int(keep_id)


def test_full_mode_still_preserves_name_on_rescan(test_db, monkeypatch):
    monkeypatch.setenv("FACE_GALLERY_CLUSTER_MODE", "full")
    get_settings.cache_clear()
    assert get_settings().cluster_mode == "full"

    lid = _insert_library(test_db)
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    near = np.array([0.99, 0.05, 0.0], dtype=np.float32)
    near /= np.linalg.norm(near)
    _insert_face(lid, base, path="a.jpg")
    _insert_face(lid, near, path="a.jpg")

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
        get_settings.cache_clear()

    assert row is not None
    assert row[0] == person_id
    assert row[1] == "Alice"


def test_force_does_not_override_incremental_assignments(test_db):
    """Already-assigned faces keep person_id under incremental; only null faces are assigned."""
    lid = _insert_library(test_db)
    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face(lid, emb, path="a.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        stable_face_id = int(
            session.execute(text("SELECT id FROM faces LIMIT 1")).scalar_one()
        )

        near = np.array([0.98, 0.1, 0.0], dtype=np.float32)
        near /= np.linalg.norm(near)
        _insert_face(lid, near, path="b.jpg", person_id=None)

        assert cluster_library_faces_incremental(session, lid) == 1

        assert (
            int(
                session.execute(
                    text("SELECT person_id FROM faces WHERE id = :fid"),
                    {"fid": stable_face_id},
                ).scalar_one()
            )
            == person_id
        )
        name = session.execute(
            text("SELECT display_name FROM persons WHERE id = :pid"),
            {"pid": person_id},
        ).scalar_one()
        face_count = session.execute(
            text("SELECT face_count FROM persons WHERE id = :pid"),
            {"pid": person_id},
        ).scalar_one()
    finally:
        session.close()

    assert name == "Alice"
    assert int(face_count) == 2


def test_incremental_cluster_then_match_groups_near_faces(test_db):
    """New faces are DBSCAN'd together, then the cluster rematches to Alice."""
    lid = _insert_library(test_db)
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    _insert_face(lid, base, path="seed.jpg")

    session = get_session()
    try:
        assert cluster_library_faces_incremental(session, lid) == 1
        person_id = session.execute(
            text("SELECT id FROM persons WHERE library_id = :lid"),
            {"lid": lid},
        ).scalar_one()
        session.execute(
            text("UPDATE persons SET display_name = :name WHERE id = :pid"),
            {"name": "Alice", "pid": person_id},
        )
        commit_session(session)

        a = np.array([0.99, 0.05, 0.0], dtype=np.float32)
        b = np.array([0.98, 0.08, 0.0], dtype=np.float32)
        a /= np.linalg.norm(a)
        b /= np.linalg.norm(b)
        _insert_face(lid, a, path="n1.jpg", person_id=None)
        _insert_face(lid, b, path="n2.jpg", person_id=None)

        assert cluster_library_faces_incremental(session, lid) == 1
        rows = session.execute(
            text(
                "SELECT id, display_name, face_count FROM persons WHERE library_id = :lid"
            ),
            {"lid": lid},
        ).fetchall()
        unassigned = session.execute(
            text(
                """
                SELECT COUNT(*) FROM faces f
                JOIN photos p ON p.id = f.photo_id
                WHERE p.library_id = :lid AND f.person_id IS NULL
                """
            ),
            {"lid": lid},
        ).scalar_one()
    finally:
        session.close()

    assert len(rows) == 1
    assert int(rows[0][0]) == person_id
    assert rows[0][1] == "Alice"
    assert int(rows[0][2]) == 3
    assert int(unassigned) == 0
