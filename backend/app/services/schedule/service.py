"""学習計画を DB に保存する処理（テストの登録・計画の生成・再計画）。

planner.py（純粋な計算）と DB の橋渡しをする。
"""

import re
from collections import defaultdict
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Exam, ExamSubject, PlanTask, ScopeItem, Subject, Unit, WeakPoint
from app.services.schedule.content_writer import template_detail
from app.services.schedule.planner import PlanItem, PlanSubject, make_plan

MAX_SCOPE_LINES = 30
LEARNING_KINDS = ("learn", "practice")
# 行頭の「・」「-」「1.」「(1)」などの記号は取り除く
_BULLET = re.compile(r"^\s*(?:[・\-*●○◆■]|\(?\d+[.)）]|\d+\s)\s*")


def parse_scope(text: str) -> list[str]:
    """範囲のテキスト（1行に1単元）を単元名のリストにする。"""
    titles: list[str] = []
    for line in text.splitlines():
        title = _BULLET.sub("", line).strip()[:50]
        if title and title not in titles:
            titles.append(title)
    return titles[:MAX_SCOPE_LINES]


def _unit_for(db: Session, subject: Subject, title: str) -> Unit:
    """範囲の行を教科の単元と結びつける。なければ単元として登録する。

    単元にしておくと、AI家庭教師で測った理解度や苦手分野を計画に反映できる。
    """
    key = title.casefold().replace(" ", "").replace("　", "")
    for unit in subject.units:
        if unit.name.casefold().replace(" ", "").replace("　", "") == key:
            return unit
    unit = Unit(subject_id=subject.id, name=title)
    subject.units.append(unit)
    db.flush()
    return unit


def add_exam_subject(db: Session, exam: Exam, subject: Subject, self_rating: str, scope_text: str) -> None:
    titles = parse_scope(scope_text)
    if not titles:
        # 範囲が空なら、登録済みの単元を範囲とみなす。それもなければ教科全体を1つの単元にする
        titles = [u.name for u in subject.units][:MAX_SCOPE_LINES] or [f"{subject.name}の範囲全体"]
    es = ExamSubject(subject_id=subject.id, self_rating=self_rating, scope_text="\n".join(titles))
    exam.subjects.append(es)
    # テスト登録で選んだ得意・苦手を、教科の自己評価にも反映する（ホームやAI先生と食い違わないように）
    subject.self_rating = self_rating
    for i, title in enumerate(titles):
        unit = _unit_for(db, subject, title)
        es.items.append(ScopeItem(unit_id=unit.id, title=title, order=i))
    db.flush()


def open_weak_points_by_unit(db: Session, unit_ids: list[int]) -> dict[int, list[str]]:
    rows = db.scalars(
        select(WeakPoint)
        .where(WeakPoint.unit_id.in_(unit_ids), WeakPoint.status == "open")
        .order_by(WeakPoint.times_seen.desc(), WeakPoint.updated_at.desc())
    ).all()
    result: dict[int, list[str]] = defaultdict(list)
    for wp in rows:
        result[wp.unit_id].append(wp.description)
    return result


def _progress(tasks: list[PlanTask]) -> dict[int, dict]:
    """残しておく予定から、単元ごとに「どれだけ済んだか」を集める。"""
    progress: dict[int, dict] = defaultdict(lambda: {"minutes": 0, "reviewed": False, "final": False})
    for t in tasks:
        if t.scope_item_id is None:
            continue
        p = progress[t.scope_item_id]
        spent = t.planned_minutes if t.status == "done" else t.actual_minutes
        if t.kind in LEARNING_KINDS:
            p["minutes"] += max(spent, t.actual_minutes)
        elif t.status == "done" and t.kind == "review":
            p["reviewed"] = True
        elif t.status == "done" and t.kind == "final":
            p["final"] = True
    return progress


def generate_plan(db: Session, exam: Exam, today: date) -> None:
    """今日からテスト前日までの予定を（作り直して）保存する。

    - 完了した予定・途中まで進めた予定・スキップした予定はそのまま残す（記録として）
    - 過去の日の未完了の予定は「繰り越し」にして、その分を今日以降に組み直す
    - 今日以降の未着手の予定は消して、新しく作り直す
    """
    keep: list[PlanTask] = []
    # 消す予定に AI が書いた内容があれば、同じ単元・同じ種類の新しい予定で使い回す（AI の待ち時間を減らす）
    reusable: dict[tuple[int | None, str], list[str]] = defaultdict(list)
    for t in list(exam.tasks):
        touched = t.status != "todo" or t.actual_minutes > 0
        if t.date < today:
            if t.status == "todo":
                t.status = "skipped"
                t.meta = {**t.meta, "carried_over": True}
            keep.append(t)
        elif touched:
            keep.append(t)
        else:
            if t.detail_source == "ai":
                reusable[(t.scope_item_id, t.kind)].append(t.detail)
            exam.tasks.remove(t)
    db.flush()

    progress = _progress(keep)
    used: dict[date, int] = defaultdict(int)
    for t in keep:
        if t.date >= today:
            used[t.date] += t.planned_minutes if t.status == "done" else t.actual_minutes

    subjects = {s.id: s for s in db.scalars(select(Subject)).all()}
    units = {u.id: u for u in db.scalars(select(Unit)).all()}
    unit_ids = [it.unit_id for es in exam.subjects for it in es.items if it.unit_id]
    weak = open_weak_points_by_unit(db, unit_ids)

    plan_subjects: list[PlanSubject] = []
    item_info: dict[int, ScopeItem] = {}
    for es in exam.subjects:
        items = []
        for it in es.items:
            unit = units.get(it.unit_id) if it.unit_id else None
            # 単元ごとの自己評価が「普通」以外ならそちらを優先する
            rating = unit.self_rating if unit and unit.self_rating != "normal" else es.self_rating
            p = progress.get(it.id, {"minutes": 0, "reviewed": False, "final": False})
            items.append(
                PlanItem(
                    key=it.id,
                    subject_id=es.subject_id,
                    title=it.title,
                    rating=rating,
                    mastery=unit.mastery if unit else None,
                    weak_points=len(weak.get(it.unit_id, [])),
                    done_minutes=p["minutes"],
                    reviewed=p["reviewed"],
                    final_done=p["final"],
                )
            )
            item_info[it.id] = it
        plan_subjects.append(
            PlanSubject(es.subject_id, subjects[es.subject_id].name, es.self_rating, items)
        )

    result = make_plan(
        plan_subjects,
        today=today,
        exam_date=exam.exam_date,
        daily_minutes=exam.daily_minutes,
        used_minutes=used,
    )

    order_base: dict[date, int] = defaultdict(int)
    for t in keep:
        order_base[t.date] = max(order_base[t.date], t.order + 1)
    for draft in result.tasks:
        item = item_info.get(draft.item_key) if draft.item_key else None
        weak_list = weak.get(item.unit_id, []) if item and item.unit_id else []
        previous = reusable.get((draft.item_key, draft.kind))
        from_ai = bool(previous)
        detail = previous.pop(0) if previous else template_detail(draft.kind, draft.title, weak_list[:1])
        exam.tasks.append(
            PlanTask(
                date=draft.date,
                order=order_base[draft.date],
                subject_id=draft.subject_id,
                scope_item_id=draft.item_key,
                kind=draft.kind,
                title=draft.title,
                detail=detail,
                detail_source="ai" if from_ai else "template",
                planned_minutes=draft.minutes,
                meta={"unit_id": item.unit_id if item else None},
            )
        )
        order_base[draft.date] += 1

    exam.warnings = result.warnings
    exam.planned_at = datetime.now(timezone.utc)
    db.flush()


def get_today() -> date:
    """「今日」の日付。FastAPI の Depends で使い、テストでは好きな日付に差し替える。"""
    return date.today()


def behind_tasks(exam: Exam, today: date) -> list[PlanTask]:
    """過去の日で、まだ終わっていない予定（＝遅れ）。"""
    return [t for t in exam.tasks if t.date < today and t.status == "todo"]
