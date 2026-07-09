from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from face_gallery.api.deps import get_db
from face_gallery.db.connection import commit_session
from face_gallery.models.person import PersonListResponse, PersonMergeRequest, PersonOut, PersonUpdate
from face_gallery.models.photo import PhotoListResponse, PhotoOut
from face_gallery.services.person_merge import merge_persons

router = APIRouter(prefix="/persons", tags=["persons"])

_PERSON_SELECT = """
    SELECT p.id, p.library_id, p.display_name, p.face_count, p.representative_face_id,
           (SELECT COUNT(*) FROM photo_persons pp WHERE pp.person_id = p.id) AS photo_count
    FROM persons p
    WHERE p.id = :pid
"""


def _normalize_display_name(display_name: str | None) -> str | None:
    if display_name is None:
        return None
    trimmed = display_name.strip()
    return trimmed if trimmed else None


def _row_to_person_out(row) -> PersonOut:
    return PersonOut(
        id=row[0],
        library_id=row[1],
        display_name=row[2],
        face_count=row[3],
        photo_count=row[5],
        representative_face_id=row[4],
    )


@router.get("", response_model=PersonListResponse)
def list_persons(
    library_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PersonListResponse:
    if library_id is not None:
        rows = db.execute(
            text(
                """
                SELECT p.id, p.library_id, p.display_name, p.face_count, p.representative_face_id,
                       (SELECT COUNT(*) FROM photo_persons pp WHERE pp.person_id = p.id) AS photo_count
                FROM persons p
                WHERE p.library_id = :lid
                ORDER BY photo_count DESC, p.id
                """
            ),
            {"lid": library_id},
        ).fetchall()
    else:
        rows = db.execute(
            text(
                """
                SELECT p.id, p.library_id, p.display_name, p.face_count, p.representative_face_id,
                       (SELECT COUNT(*) FROM photo_persons pp WHERE pp.person_id = p.id) AS photo_count
                FROM persons p
                ORDER BY photo_count DESC, p.id
                """
            )
        ).fetchall()
    items = [
        PersonOut(
            id=r[0],
            library_id=r[1],
            display_name=r[2],
            face_count=r[3],
            photo_count=r[5],
            representative_face_id=r[4],
        )
        for r in rows
    ]
    return PersonListResponse(items=items, library_id=library_id)


@router.post("/merge", response_model=PersonOut)
def merge_persons_route(
    body: PersonMergeRequest,
    db: Session = Depends(get_db),
) -> PersonOut:
    try:
        merge_persons(db, body.source_person_id, body.target_person_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = db.execute(text(_PERSON_SELECT), {"pid": body.target_person_id}).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Person not found")
    return _row_to_person_out(row)


@router.patch("/{person_id}", response_model=PersonOut)
def update_person(
    person_id: int,
    body: PersonUpdate,
    db: Session = Depends(get_db),
) -> PersonOut:
    name = _normalize_display_name(body.display_name)
    result = db.execute(
        text("UPDATE persons SET display_name = :name WHERE id = :pid"),
        {"name": name, "pid": person_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Person not found")
    commit_session(db)
    row = db.execute(text(_PERSON_SELECT), {"pid": person_id}).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Person not found")
    return _row_to_person_out(row)


@router.delete("/{person_id}", status_code=204, response_class=Response)
def delete_person(person_id: int, db: Session = Depends(get_db)) -> Response:
    row = db.execute(
        text("SELECT id FROM persons WHERE id = :pid"),
        {"pid": person_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Person not found")
    db.execute(text("DELETE FROM persons WHERE id = :pid"), {"pid": person_id})
    commit_session(db)
    return Response(status_code=204)


@router.get("/{person_id}/photos", response_model=PhotoListResponse)
def person_photos(
    person_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PhotoListResponse:
    total = db.execute(
        text("SELECT COUNT(*) FROM photo_persons WHERE person_id = :pid"),
        {"pid": person_id},
    ).scalar_one()
    offset = (page - 1) * page_size
    rows = db.execute(
        text(
            """
            SELECT ph.id, ph.library_id, ph.path, ph.face_count
            FROM photos ph
            JOIN photo_persons pp ON pp.photo_id = ph.id
            WHERE pp.person_id = :pid
            ORDER BY ph.path
            LIMIT :lim OFFSET :off
            """
        ),
        {"pid": person_id, "lim": page_size, "off": offset},
    ).fetchall()
    items = [
        PhotoOut(id=r[0], library_id=r[1], path=r[2], face_count=r[3]) for r in rows
    ]
    return PhotoListResponse(items=items, total=total, page=page, page_size=page_size)
