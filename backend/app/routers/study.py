"""勉強の記録（タイマー）と集計の API。"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import PlanTask, StudySession, Subject
from app.routers.schedule import task_out
from app.schemas.study import (
    DayStat,
    StudySessionCreate,
    StudySessionOut,
    StudySessionSaved,
    StudySummary,
    SubjectStat,
    WeekStat,
)
from app.services.schedule.service import get_today
from app.services.study import stats

router = APIRouter(tags=["study"])


def local_date(dt: datetime) -> date:
    """UTC などの時刻を、このPCの地域の日付にする（日本なら日本時間の日付）。"""
    return dt.astimezone().date()


@router.post("/study-sessions", response_model=StudySessionSaved, status_code=status.HTTP_201_CREATED)
def create_session(body: StudySessionCreate, db: Session = Depends(get_db)):
    if body.ended_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "未来の時刻は記録できません。PCの時計を確認してください")
    task = None
    subject_id = body.subject_id
    if body.plan_task_id is not None:
        task = db.get(PlanTask, body.plan_task_id)
        if task is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "予定が見つかりません")
        if subject_id is None:
            subject_id = task.subject_id  # 予定から始めたなら、教科は予定のもの
    if subject_id is not None and db.get(Subject, subject_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "教科が見つかりません")

    session = StudySession(
        subject_id=subject_id,
        plan_task_id=body.plan_task_id,
        started_at=body.started_at,
        ended_at=body.ended_at,
        study_date=local_date(body.started_at),
        planned_seconds=body.planned_seconds,
        actual_seconds=body.actual_seconds,
        note=body.note.strip(),
    )
    if task is not None:
        # 予定の実績時間に足す（スケジュールの「進み具合」や再計画に使われる）
        added = stats.to_minutes(body.actual_seconds)
        task.actual_minutes += added
        session.task_minutes_added = added
        if body.complete_task and task.status != "done":
            task.status = "done"
            task.completed_at = datetime.now(timezone.utc)
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"session": session, "task": task_out(task) if task else None}


@router.get("/study-sessions", response_model=list[StudySessionOut])
def list_sessions(limit: int = Query(default=20, ge=1, le=200), db: Session = Depends(get_db)):
    stmt = select(StudySession).order_by(StudySession.started_at.desc()).limit(limit)
    return db.scalars(stmt).all()


@router.delete("/study-sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, db: Session = Depends(get_db)):
    session = db.get(StudySession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "記録が見つかりません")
    if session.plan_task_id is not None and session.task_minutes_added:
        task = db.get(PlanTask, session.plan_task_id)
        if task is not None:  # 予定に足した実績時間も元に戻す
            task.actual_minutes = max(0, task.actual_minutes - session.task_minutes_added)
    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- 集計 ----------------


@router.get("/stats/summary", response_model=StudySummary)
def get_summary(db: Session = Depends(get_db), today: date = Depends(get_today)):
    return stats.summary(db, today)


@router.get("/stats/daily", response_model=list[DayStat])
def get_daily(
    days: int = Query(default=14, ge=1, le=92),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
):
    return stats.daily(db, today, days)


@router.get("/stats/weekly", response_model=list[WeekStat])
def get_weekly(
    weeks: int = Query(default=8, ge=1, le=52),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
):
    return stats.weekly(db, today, weeks)


@router.get("/stats/subjects", response_model=list[SubjectStat])
def get_subjects(
    days: int = Query(default=30, ge=0, le=3650, description="直近の日数。0 ならすべての期間"),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
):
    return stats.by_subject(db, today, days or None)
