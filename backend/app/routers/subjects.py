"""教科・単元の API。"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Subject, Unit
from app.schemas.subject import (
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    UnitCreate,
    UnitOut,
    UnitUpdate,
)

router = APIRouter(tags=["subjects"])


def _get_subject(db: Session, subject_id: int) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "教科が見つかりません")
    return subject


def _get_unit(db: Session, unit_id: int) -> Unit:
    unit = db.get(Unit, unit_id)
    if unit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "単元が見つかりません")
    return unit


def _commit_or_conflict(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from None


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(db: Session = Depends(get_db)):
    stmt = select(Subject).options(selectinload(Subject.units)).order_by(Subject.id)
    return db.scalars(stmt).all()


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(body: SubjectCreate, db: Session = Depends(get_db)):
    subject = Subject(**body.model_dump())
    db.add(subject)
    _commit_or_conflict(db, f"「{body.name}」はすでに登録されています")
    db.refresh(subject)
    return subject


@router.patch("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, body: SubjectUpdate, db: Session = Depends(get_db)):
    subject = _get_subject(db, subject_id)
    # exclude_unset: 送られてきた項目だけを更新する
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(subject, key, value)
    _commit_or_conflict(db, "同じ名前の教科がすでにあります")
    db.refresh(subject)
    return subject


@router.delete("/subjects/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(subject_id: int, db: Session = Depends(get_db)):
    db.delete(_get_subject(db, subject_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/subjects/{subject_id}/units", response_model=UnitOut, status_code=status.HTTP_201_CREATED
)
def create_unit(subject_id: int, body: UnitCreate, db: Session = Depends(get_db)):
    _get_subject(db, subject_id)
    unit = Unit(subject_id=subject_id, **body.model_dump())
    db.add(unit)
    db.commit()
    db.refresh(unit)
    return unit


@router.patch("/units/{unit_id}", response_model=UnitOut)
def update_unit(unit_id: int, body: UnitUpdate, db: Session = Depends(get_db)):
    unit = _get_unit(db, unit_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(unit, key, value)
    db.commit()
    db.refresh(unit)
    return unit


@router.delete("/units/{unit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_unit(unit_id: int, db: Session = Depends(get_db)):
    db.delete(_get_unit(db, unit_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
