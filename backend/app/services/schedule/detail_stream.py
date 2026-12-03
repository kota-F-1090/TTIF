"""AI に1日分ずつ学習内容を書かせ、書けた日から画面に届ける（Server-Sent Events）。

1日分に数十秒かかるので、全部終わるまで待たせず、1日書けるごとに保存して送る。
途中で画面を閉じても、それまでに書いた日の内容は保存されている。

イベント：
  start … これから書く日数
  day   … 1日分を書き終えた（その日の予定の一覧）
  error … AI に接続できないなど（ここで止める）
  done  … 完了
"""

import logging
from collections.abc import AsyncIterator
from datetime import date

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Exam, PlanTask, Subject, Unit
from app.services.app_settings import get_model
from app.services.learner.profile import LEVEL_LABELS, explanation_level
from app.services.llm.base import LLMClient, LLMError
from app.services.schedule.content_writer import TaskBrief, write_day
from app.services.schedule.service import open_weak_points_by_unit
from app.services.tutor.chat import sse

log = logging.getLogger(__name__)


def pending_days(exam: Exam, today: date) -> list[date]:
    """今日以降で、まだ定型文のままの予定がある日。"""
    return sorted(
        {t.date for t in exam.tasks if t.date >= today and t.status == "todo" and t.detail_source == "template"}
    )


async def write_details(
    exam_id: int, today: date, max_days: int, llm: LLMClient, task_out
) -> AsyncIterator[str]:
    db = SessionLocal()  # ストリーミング中ずっと使うので、リクエストとは別に自前で開く
    try:
        exam = db.get(Exam, exam_id)
        if exam is None:
            yield sse("error", {"message": "テストが見つかりません"})
            return
        model = get_model(db)
        days = pending_days(exam, today)[:max_days]
        yield sse("start", {"total": len(days), "model": model})

        subjects = {s.id: s for s in db.scalars(select(Subject)).all()}
        written = 0
        for day in days:
            tasks: list[PlanTask] = [
                t for t in exam.tasks if t.date == day and t.status == "todo" and t.detail_source == "template"
            ]
            unit_ids = [t.meta.get("unit_id") for t in tasks if t.meta.get("unit_id")]
            weak = open_weak_points_by_unit(db, unit_ids)
            briefs = []
            for t in tasks:
                unit = db.get(Unit, t.meta["unit_id"]) if t.meta.get("unit_id") else None
                subject = subjects[t.subject_id]
                rating = unit.self_rating if unit and unit.self_rating != "normal" else subject.self_rating
                level = LEVEL_LABELS[explanation_level(unit.mastery if unit else None, rating)]
                briefs.append(
                    TaskBrief(
                        subject=subject.name,
                        title=t.title,
                        kind=t.kind,
                        minutes=t.planned_minutes,
                        level=level,
                        weak_points=weak.get(unit.id, []) if unit else [],
                    )
                )
            try:
                result = await write_day(
                    llm, model, exam.name, day, (exam.exam_date - day).days, briefs
                )
            except LLMError as e:
                yield sse("error", {"message": e.message})
                return
            for i, t in enumerate(tasks, 1):
                if i in result:
                    t.detail = result[i]
                    t.detail_source = "ai"
            db.commit()
            written += 1 if result else 0
            yield sse(
                "day",
                {
                    "date": day.isoformat(),
                    "ok": bool(result),
                    "tasks": [task_out(t).model_dump(mode="json") for t in tasks],
                },
            )
        yield sse("done", {"written_days": written, "remaining_days": len(pending_days(exam, today))})
    except Exception:
        log.exception("学習内容の生成中にエラー")
        yield sse("error", {"message": "学習内容の生成中に予期しないエラーが発生しました"})
    finally:
        db.close()
