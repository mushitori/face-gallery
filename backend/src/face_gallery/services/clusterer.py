from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.cluster import DBSCAN
from sqlalchemy import text
from sqlalchemy.orm import Session

from face_gallery.config import get_settings
from face_gallery.db.connection import commit_session
from face_gallery.services.person_name_matching import match_clusters_to_persons
from face_gallery.services.thumbnail import blob_to_embedding


@dataclass
class _ClusterInfo:
    face_ids: list[int]
    centroid: np.ndarray
    rep_face_id: int


def _load_existing_persons(session: Session, library_id: int) -> list[tuple[int, str | None, np.ndarray]]:
    rows = session.execute(
        text(
            """
            SELECT id, display_name, centroid
            FROM persons
            WHERE library_id = :lid AND centroid IS NOT NULL
            """
        ),
        {"lid": library_id},
    ).fetchall()
    return [(int(r[0]), r[1], blob_to_embedding(r[2])) for r in rows]


def _count_persons(session: Session, library_id: int) -> int:
    return int(
        session.execute(
            text("SELECT COUNT(*) FROM persons WHERE library_id = :lid"),
            {"lid": library_id},
        ).scalar_one()
    )


def _build_cluster(
    label: int,
    labels: np.ndarray,
    ids: list[int],
    embs: np.ndarray,
    scores: np.ndarray,
) -> _ClusterInfo:
    mask = labels == label
    cluster_ids = [ids[i] for i in range(len(ids)) if mask[i]]
    cluster_embs = embs[mask]
    centroid = cluster_embs.mean(axis=0)
    norm = np.linalg.norm(centroid)
    if norm > 0:
        centroid = centroid / norm

    dists = np.linalg.norm(cluster_embs - centroid, axis=1)
    best_idx = int(np.argmin(dists + (1.0 - scores[mask]) * 0.01))
    rep_face_id = cluster_ids[best_idx]
    return _ClusterInfo(face_ids=cluster_ids, centroid=centroid, rep_face_id=rep_face_id)


def _assign_person_to_cluster(
    session: Session,
    library_id: int,
    cluster: _ClusterInfo,
    person_id: int,
) -> None:
    centroid_blob = cluster.centroid.astype(np.float32).tobytes()
    session.execute(
        text(
            """
            UPDATE persons
            SET face_count = :fc, centroid = :centroid, representative_face_id = :rep
            WHERE id = :pid
            """
        ),
        {
            "fc": len(cluster.face_ids),
            "centroid": centroid_blob,
            "rep": cluster.rep_face_id,
            "pid": person_id,
        },
    )
    for fid in cluster.face_ids:
        session.execute(
            text("UPDATE faces SET person_id = :pid WHERE id = :fid"),
            {"pid": person_id, "fid": fid},
        )
    session.execute(
        text(
            """
            UPDATE persons SET face_thumbnail = (
                SELECT face_thumbnail FROM faces WHERE id = representative_face_id
            ) WHERE id = :pid
            """
        ),
        {"pid": person_id},
    )


def _insert_person_for_cluster(
    session: Session,
    library_id: int,
    cluster: _ClusterInfo,
) -> int:
    centroid_blob = cluster.centroid.astype(np.float32).tobytes()
    session.execute(
        text(
            """
            INSERT INTO persons (library_id, face_count, centroid, representative_face_id)
            VALUES (:lid, :fc, :centroid, :rep)
            """
        ),
        {
            "lid": library_id,
            "fc": len(cluster.face_ids),
            "centroid": centroid_blob,
            "rep": cluster.rep_face_id,
        },
    )
    person_id = int(session.execute(text("SELECT last_insert_rowid()")).scalar_one())
    for fid in cluster.face_ids:
        session.execute(
            text("UPDATE faces SET person_id = :pid WHERE id = :fid"),
            {"pid": person_id, "fid": fid},
        )
    session.execute(
        text(
            """
            UPDATE persons SET face_thumbnail = (
                SELECT face_thumbnail FROM faces WHERE id = representative_face_id
            ) WHERE id = :pid
            """
        ),
        {"pid": person_id},
    )
    return person_id


def _delete_orphan_persons(session: Session, library_id: int) -> None:
    session.execute(
        text(
            """
            DELETE FROM persons
            WHERE library_id = :lid
              AND id NOT IN (
                SELECT DISTINCT f.person_id
                FROM faces f
                JOIN photos p ON p.id = f.photo_id
                WHERE p.library_id = :lid AND f.person_id IS NOT NULL
              )
            """
        ),
        {"lid": library_id},
    )


def _rebuild_photo_persons(session: Session, library_id: int) -> None:
    session.execute(
        text(
            "DELETE FROM photo_persons WHERE person_id IN (SELECT id FROM persons WHERE library_id = :lid)"
        ),
        {"lid": library_id},
    )
    session.execute(
        text(
            """
            INSERT OR IGNORE INTO photo_persons (photo_id, person_id)
            SELECT DISTINCT f.photo_id, f.person_id
            FROM faces f
            JOIN photos p ON p.id = f.photo_id
            WHERE p.library_id = :lid AND f.person_id IS NOT NULL
            """
        ),
        {"lid": library_id},
    )


def _refresh_person_from_faces(session: Session, person_id: int) -> None:
    """Recompute centroid, face_count, representative, thumbnail. Never clears display_name."""
    rows = session.execute(
        text(
            """
            SELECT id, embedding, det_score
            FROM faces
            WHERE person_id = :pid AND embedding IS NOT NULL
            """
        ),
        {"pid": person_id},
    ).fetchall()
    if not rows:
        return

    ids = [int(r[0]) for r in rows]
    embs = np.stack([blob_to_embedding(r[1]) for r in rows])
    scores = np.array([float(r[2] or 0.0) for r in rows], dtype=np.float32)
    centroid = embs.mean(axis=0)
    norm = np.linalg.norm(centroid)
    if norm > 0:
        centroid = centroid / norm
    dists = np.linalg.norm(embs - centroid, axis=1)
    best_idx = int(np.argmin(dists + (1.0 - scores) * 0.01))
    rep_face_id = ids[best_idx]

    session.execute(
        text(
            """
            UPDATE persons
            SET face_count = :fc, centroid = :centroid, representative_face_id = :rep
            WHERE id = :pid
            """
        ),
        {
            "fc": len(ids),
            "centroid": centroid.astype(np.float32).tobytes(),
            "rep": rep_face_id,
            "pid": person_id,
        },
    )
    session.execute(
        text(
            """
            UPDATE persons SET face_thumbnail = (
                SELECT face_thumbnail FROM faces WHERE id = representative_face_id
            ) WHERE id = :pid
            """
        ),
        {"pid": person_id},
    )


def _dbscan_clusters(
    ids: list[int],
    embs: np.ndarray,
    scores: np.ndarray,
    *,
    eps: float,
    min_samples: int,
) -> list[_ClusterInfo]:
    clustering = DBSCAN(
        eps=eps,
        min_samples=min_samples,
        metric="cosine",
        n_jobs=-1,
    )
    labels = clustering.fit_predict(embs)
    unique_labels = sorted({int(l) for l in labels if int(l) >= 0})
    return [_build_cluster(label, labels, ids, embs, scores) for label in unique_labels]


def cluster_library_faces(session: Session, library_id: int) -> int:
    settings = get_settings()
    rows = session.execute(
        text(
            """
            SELECT f.id, f.embedding, f.det_score
            FROM faces f
            JOIN photos p ON p.id = f.photo_id
            WHERE p.library_id = :lid AND f.embedding IS NOT NULL
            """
        ),
        {"lid": library_id},
    ).fetchall()
    if not rows:
        session.execute(
            text("DELETE FROM persons WHERE library_id = :lid"),
            {"lid": library_id},
        )
        commit_session(session)
        return 0

    ids = [r[0] for r in rows]
    embs = np.stack([blob_to_embedding(r[1]) for r in rows])
    scores = np.array([r[2] for r in rows], dtype=np.float32)
    commit_session(session)

    old_persons = _load_existing_persons(session, library_id)

    clusters = _dbscan_clusters(
        ids,
        embs,
        scores,
        eps=settings.dbscan_eps,
        min_samples=settings.dbscan_min_samples,
    )

    session.execute(
        text(
            "UPDATE faces SET person_id = NULL WHERE photo_id IN (SELECT id FROM photos WHERE library_id = :lid)"
        ),
        {"lid": library_id},
    )
    commit_session(session)

    matches: dict[int, int] = {}
    if clusters and old_persons:
        new_centroid_matrix = np.stack([c.centroid for c in clusters])
        matches = match_clusters_to_persons(
            old_persons,
            new_centroid_matrix,
            settings.person_name_match_min_similarity,
        )

    person_count = 0
    for cluster_idx, cluster in enumerate(clusters):
        if cluster_idx in matches:
            person_id = matches[cluster_idx]
            _assign_person_to_cluster(session, library_id, cluster, person_id)
        else:
            _insert_person_for_cluster(session, library_id, cluster)
        person_count += 1
        commit_session(session)

    _delete_orphan_persons(session, library_id)
    _rebuild_photo_persons(session, library_id)
    commit_session(session)
    return person_count


def _assign_faces_to_person(session: Session, face_ids: list[int], person_id: int) -> None:
    for fid in face_ids:
        session.execute(
            text("UPDATE faces SET person_id = :pid WHERE id = :fid"),
            {"pid": person_id, "fid": fid},
        )


def cluster_library_faces_incremental(session: Session, library_id: int) -> int:
    """Assign only unassigned faces; keep existing person_id links and display_name.

    Strategy (aligned with full clustering rematch):
    1. DBSCAN all new faces together
    2. Match each new cluster centroid to existing persons
    3. Reuse person ids for matches; insert persons for unmatched clusters
    """
    settings = get_settings()

    new_rows = session.execute(
        text(
            """
            SELECT f.id, f.embedding, f.det_score
            FROM faces f
            JOIN photos p ON p.id = f.photo_id
            WHERE p.library_id = :lid
              AND f.embedding IS NOT NULL
              AND f.person_id IS NULL
            """
        ),
        {"lid": library_id},
    ).fetchall()

    if not new_rows:
        _delete_orphan_persons(session, library_id)
        _rebuild_photo_persons(session, library_id)
        commit_session(session)
        return _count_persons(session, library_id)

    new_ids = [int(r[0]) for r in new_rows]
    new_embs = np.stack([blob_to_embedding(r[1]) for r in new_rows])
    new_scores = np.array([float(r[2] or 0.0) for r in new_rows], dtype=np.float32)

    clusters = _dbscan_clusters(
        new_ids,
        new_embs,
        new_scores,
        eps=settings.dbscan_eps,
        min_samples=settings.dbscan_min_samples,
    )
    if not clusters:
        _delete_orphan_persons(session, library_id)
        _rebuild_photo_persons(session, library_id)
        commit_session(session)
        return _count_persons(session, library_id)

    persons = _load_existing_persons(session, library_id)
    matches: dict[int, int] = {}
    if persons:
        new_centroid_matrix = np.stack([c.centroid for c in clusters])
        matches = match_clusters_to_persons(
            persons,
            new_centroid_matrix,
            settings.person_name_match_min_similarity,
        )

    touched_person_ids: set[int] = set()
    for cluster_idx, cluster in enumerate(clusters):
        if cluster_idx in matches:
            person_id = matches[cluster_idx]
            _assign_faces_to_person(session, cluster.face_ids, person_id)
            touched_person_ids.add(person_id)
        else:
            _insert_person_for_cluster(session, library_id, cluster)
        commit_session(session)

    for person_id in sorted(touched_person_ids):
        _refresh_person_from_faces(session, person_id)

    commit_session(session)
    _delete_orphan_persons(session, library_id)
    _rebuild_photo_persons(session, library_id)
    commit_session(session)
    return _count_persons(session, library_id)
