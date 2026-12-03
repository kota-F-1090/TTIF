"""学習スケジュール（テスト・計画・日ごとの予定）の API。"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Exam, ExamSubject, PlanTask, Subject
from app.schemas.schedule import (
    ExamCreate,
    ExamDetail,
    ExamProgress,
    ExamSummary,
    ExamUpdate,
    PlanTaskOut,
    PlanTaskUpdate,
    TodayTask,
)
from app.services.llm.ollama_client import OllamaClient, get_llm_client
from app.services.schedule.detail_stream import pending_days, write_details
from app.services.schedule.service import (
    add_exam_subject,
    behind_tasks,
    generate_plan,
    get_today,
)

router = APIRouter(tags=["schedule"])

MAX_DAYS_AHEAD = 180


# ---------------- 変換 ----------------


def task_out(t: PlanTask) -> PlanTaskOut:
    return PlanTaskOut(
        id=t.id,
        exam_id=t.exam_id,
        date=t.date,
        order=t.order,
        subject_id=t.subject_id,
        scope_item_id=t.scope_item_id,
        unit_id=(t.meta or {}).get("unit_id"),
        kind=t.kind,
        title=t.title,
        detail=t.detail,
        detail_source=t.detail_source,
        planned_minutes=t.planned_minutes,
        actual_minutes=t.actual_minutes,
        status=t.status,
        carried_over=bool((t.meta or {}).get("carried_over")),
    )


def _progress(exam: Exam, today: date) -> ExamProgress:
    active = [t for t in exam.tasks if not (t.meta or {}).get("carried_over")]
    behind = behind_tasks(exam, today)
    return ExamProgress(
        planned_minutes=sum(t.planned_minutes for t in active),
        done_minutes=sum(t.planned_minutes for t in active if t.status == "done"),
        behind_count=len(behind),
        behind_minutes=sum(t.planned_minutes for t in behind),
        template_days=len(pending_days(exam, today)),
    )


def _summary(exam: Exam, today: date) -> dict:
    return {
        "id": exam.id,
        "name": exam.name,
        "exam_date": exam.exam_date,
        "daily_minutes": exam.daily_minutes,
        "days_left": (exam.exam_date - today).days,
        "progress": _progress(exam, today),
    }


def _detail(exam: Exam, today: date) -> ExamDetail:
    tasks = sorted(exam.tasks, key=lambda t: (t.date, t.order, t.id))
    return ExamDetail(
        **_summary(exam, today),
        warnings=exam.warnings or [],
        planned_at=exam.planned_at,
        subjects=exam.subjects,
        tasks=[task_out(t) for t in tasks],
    )


# ---------------- 取得・チェック ----------------


def _load_exam(db: Session, exam_id: int) -> Exam:
    stmt = (
        select(Exam)
        .options(selectinload(Exam.subjects).selectinload(ExamSubject.items), selectinload(Exam.tasks))
        .where(Exam.id == exam_id)
    )
    exam = db.scalars(stmt).first()
    if exam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "テストが見つかりません")
    return exam


def _check_exam_date(exam_date: date, today: date) -> None:
    if exam_date <= today:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "テスト日は明日以降の日付にしてください")
    if exam_date > today + timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"テスト日は{MAX_DAYS_AHEAD}日以内にしてください")


# ---------------- テスト ----------------


@router.get("/exams", response_model=list[ExamSummary])
def list_exams(
    include_past: bool = False,
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
):
    stmt = select(Exam).options(selectinload(Exam.tasks)).order_by(Exam.exam_date, Exam.id)
    if not include_past:
        stmt = stmt.where(Exam.exam_date >= today)
    return [_summary(e, today) for e in db.scalars(stmt).all()]


@router.post("/exams", response_model=ExamDetail, status_code=status.HTTP_201_CREATED)
def create_exam(body: ExamCreate, db: Session = Depends(get_db), today: date = Depends(get_today)):
    _check_exam_date(body.exam_date, today)
    ids = [s.subject_id for s in body.subjects]
    if len(set(ids)) != len(ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "同じ教科が2回選ばれています")
    subjects = {s.id: s for s in db.scalars(select(Subject).where(Subject.id.in_(ids))).all()}
    missing = set(ids) - subjects.keys()
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "教科が見つかりません")

    exam = Exam(name=body.name, exam_date=body.exam_date, daily_minutes=body.daily_minutes)
    db.add(exam)
    for s in body.subjects:
        add_exam_subject(db, exam, subjects[s.subject_id], s.self_rating, s.scope_text)
    generate_plan(db, exam, today)
    db.commit()
    return _detail(_load_exam(db, exam.id), today)


@router.get("/exams/{exam_id}", response_model=ExamDetail)
def get_exam(exam_id: int, db: Session = Depends(get_db), today: date = Depends(get_today)):
    return _detail(_load_exam(db, exam_id), today)


@router.patch("/exams/{exam_id}", response_model=ExamDetail)
def update_exam(
    exam_id: int, body: ExamUpdate, db: Session = Depends(get_db), today: date = Depends(get_today)
):
    exam = _load_exam(db, exam_id)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "exam_date" in changes:
        _check_exam_date(changes["exam_date"], today)
    if "name" in changes:
        changes["name"] = changes["name"].strip()
    needs_replan = any(
        k in changes and changes[k] != getattr(exam, k) for k in ("exam_date", "daily_minutes")
    )
    for key, value in changes.items():
        setattr(exam, key, value)
    if needs_replan:
        # テスト日や1日の時間が変わったら、今日からの予定を組み直す
        generate_plan(db, exam, today)
    db.commit()
    return _detail(_load_exam(db, exam_id), today)


@router.delete("/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(exam_id: int, db: Session = Depends(get_db)):
    db.delete(_load_exam(db, exam_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/exams/{exam_id}/replan", response_model=ExamDetail)
def replan_exam(exam_id: int, db: Session = Depends(get_db), today: date = Depends(get_today)):
    exam = _load_exam(db, exam_id)
    if exam.exam_date <= today:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "テスト日を過ぎているため、計画を組み直せません")
    generate_plan(db, exam, today)
    db.commit()
    return _detail(_load_exam(db, exam_id), today)


@router.post("/exams/{exam_id}/details")
async def write_exam_details(
    exam_id: int,
    days: int = Query(default=7, ge=1, le=60),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
    llm: OllamaClient = Depends(get_llm_client),
):
    """AI に、今日から days 日分の具体的な学習内容を書かせる（SSE）。"""
    _load_exam(db, exam_id)
    return StreamingResponse(
        write_details(exam_id, today, days, llm, task_out),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------- 日ごとの予定 ----------------


@router.get("/plan-tasks", response_model=list[TodayTask])
def list_tasks_on(
    on: date | None = None,
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
):
    """指定した日（省略時は今日）の予定を、すべてのテストから集める。ホーム画面・タイマーで使う。"""
    day = on or today
    stmt = (
        select(PlanTask, Exam.name)
        .join(Exam)
        .where(PlanTask.date == day, Exam.exam_date > day)
        .order_by(Exam.exam_date, PlanTask.order, PlanTask.id)
    )
    return [TodayTask(**task_out(t).model_dump(), exam_name=name) for t, name in db.execute(stmt).all()]


@router.patch("/plan-tasks/{task_id}", response_model=PlanTaskOut)
def update_task(task_id: int, body: PlanTaskUpdate, db: Session = Depends(get_db)):
    task = db.get(PlanTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "予定が見つかりません")
    if body.status is not None and body.status != task.status:
        task.status = body.status
        task.completed_at = datetime.now(timezone.utc) if body.status == "done" else None
        if body.status == "todo" and (task.meta or {}).get("carried_over"):
            task.meta = {k: v for k, v in task.meta.items() if k != "carried_over"}
    if body.actual_minutes is not None:
        task.actual_minutes = body.actual_minutes
    db.commit()
    return task_out(task)
