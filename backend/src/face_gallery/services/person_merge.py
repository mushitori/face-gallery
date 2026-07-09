from __future__ import annotations

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from face_gallery.db.connection import commit_session
from face_gallery.services.thumbnail import blob_to_embedding


def _has_display_name(name: str | None) -> bool:
    return bool(name and name.strip())


def resolve_merged_display_name(
    target_name: str | None,
    source_name: str | None,
) -> str | None:
    if _has_display_name(target_name):
        return target_name.strip() if target_name else None
    if _has_display_name(source_name):
        return source_name.strip() if source_name else None
    return None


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
    rows = session.execute(
        text(
            """
            SELECT f.id, f.embedding, f.det_score
            FROM faces f
            WHERE f.person_id = :pid AND f.embedding IS NOT NULL
            """
        ),
        {"pid": person_id},
    ).fetchall()
    if not rows:
        return

    ids = [int(r[0]) for r in rows]
    embs = np.stack([blob_to_embedding(r[1]) for r in rows])
    scores = np.array([float(r[2]) for r in rows], dtype=np.float32)

    centroid = embs.mean(axis=0)
    norm = np.linalg.norm(centroid)
    if norm > 0:
        centroid = centroid / norm

    dists = np.linalg.norm(embs - centroid, axis=1)
    best_idx = int(np.argmin(dists + (1.0 - scores) * 0.01))
    rep_face_id = ids[best_idx]
    centroid_blob = centroid.astype(np.float32).tobytes()

    session.execute(
        text(
            """
            UPDATE persons
            SET face_count = :fc, centroid = :centroid, representative_face_id = :rep
            WHERE id = :pid
            """
        ),
        {"fc": len(ids), "centroid": centroid_blob, "rep": rep_face_id, "pid": person_id},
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


def merge_persons(session: Session, source_person_id: int, target_person_id: int) -> int:
    """Merge source person into target. Returns library_id of the merged person."""
    if source_person_id == target_person_id:
        raise ValueError("Cannot merge a person into themselves")

    rows = session.execute(
        text(
            """
            SELECT id, library_id, display_name
            FROM persons
            WHERE id IN (:src, :tgt)
            """
        ),
        {"src": source_person_id, "tgt": target_person_id},
    ).fetchall()
    by_id = {int(r[0]): (int(r[1]), r[2]) for r in rows}
    if source_person_id not in by_id or target_person_id not in by_id:
        raise LookupError("Person not found")

    source_lib, source_name = by_id[source_person_id]
    target_lib, target_name = by_id[target_person_id]
    if source_lib != target_lib:
        raise ValueError("Persons must belong to the same library")

    session.execute(
        text("UPDATE faces SET person_id = :tgt WHERE person_id = :src"),
        {"tgt": target_person_id, "src": source_person_id},
    )
    merged_name = resolve_merged_display_name(target_name, source_name)
    session.execute(
        text("UPDATE persons SET display_name = :name WHERE id = :pid"),
        {"name": merged_name, "pid": target_person_id},
    )
    _refresh_person_from_faces(session, target_person_id)
    session.execute(text("DELETE FROM persons WHERE id = :pid"), {"pid": source_person_id})
    _rebuild_photo_persons(session, source_lib)
    commit_session(session)
    return source_lib
