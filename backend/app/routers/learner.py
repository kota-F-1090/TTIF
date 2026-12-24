"""学習者の状態（理解度・苦手分野）の API。"""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import WeakPoint
from app.schemas.learner import LearnerSummary, WeakPointOut, WeakPointUpdate
from app.services.learner.profile import build_profile, open_weak_points

router = APIRouter(tags=["learner"])


@router.get("/learner/summary", response_model=LearnerSummary)
def learner_summary(subject_id: int | None = None, unit_id: int | None = None, db: Session = Depends(get_db)):
    """AI家庭教師の画面に出す「この教科・単元での今の状態」。"""
    profile = build_profile(db, subject_id, unit_id)
    weak = open_weak_points(db, profile.subject_id, profile.unit_id, limit=10) if profile.subject_id else []
    return LearnerSummary(
        subject_id=profile.subject_id,
        unit_id=profile.unit_id,
        mastery=profile.mastery,
        level=profile.level,
        level_label=profile.level_label,
        weak_points=weak,
    )


@router.get("/weak-points", response_model=list[WeakPointOut])
def list_weak_points(
    subject_id: int | None = None,
    unit_id: int | None = None,
    status_filter: Literal["open", "resolved", "all"] = "open",
    db: Session = Depends(get_db),
):
    stmt = select(WeakPoint).order_by(WeakPoint.times_seen.desc(), WeakPoint.updated_at.desc())
    if subject_id is not None:
        stmt = stmt.where(WeakPoint.subject_id == subject_id)
    if unit_id is not None:
        stmt = stmt.where(WeakPoint.unit_id == unit_id)
    if status_filter != "all":
        stmt = stmt.where(WeakPoint.status == status_filter)
    return db.scalars(stmt).all()


@router.patch("/weak-points/{weak_point_id}", response_model=WeakPointOut)
def update_weak_point(weak_point_id: int, body: WeakPointUpdate, db: Session = Depends(get_db)):
    wp = db.get(WeakPoint, weak_point_id)
    if wp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "苦手分野が見つかりません")
    wp.status = body.status
    wp.resolved_at = datetime.now(timezone.utc) if body.status == "resolved" else None
    db.commit()
    return wp
