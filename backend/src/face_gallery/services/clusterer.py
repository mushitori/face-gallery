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

    clustering = DBSCAN(
        eps=settings.dbscan_eps,
        min_samples=settings.dbscan_min_samples,
        metric="cosine",
        n_jobs=-1,
    )
    labels = clustering.fit_predict(embs)

    session.execute(
        text(
            "UPDATE faces SET person_id = NULL WHERE photo_id IN (SELECT id FROM photos WHERE library_id = :lid)"
        ),
        {"lid": library_id},
    )
    commit_session(session)

    unique_labels = sorted({int(l) for l in labels if int(l) >= 0})
    clusters: list[_ClusterInfo] = []
    for label in unique_labels:
        clusters.append(_build_cluster(label, labels, ids, embs, scores))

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
