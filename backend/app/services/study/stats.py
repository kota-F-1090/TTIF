"""勉強時間の集計。

集計は SQL の GROUP BY で「日 × 教科」ごとの秒数をまとめ、そこから日別・週別・教科別を作る。
1件ずつ Python で足し合わせるより速く、記録が増えても遅くなりにくい。
"""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import StudySession


def to_minutes(seconds: int) -> int:
    return int(round(seconds / 60))


def seconds_by_day_subject(db: Session, start: date | None, end: date) -> dict[date, dict[int | None, int]]:
    """{日付: {教科id: 秒}}。start が None なら最初から。"""
    stmt = (
        select(StudySession.study_date, StudySession.subject_id, func.sum(StudySession.actual_seconds))
        .where(StudySession.study_date <= end)
        .group_by(StudySession.study_date, StudySession.subject_id)
    )
    if start is not None:
        stmt = stmt.where(StudySession.study_date >= start)
    result: dict[date, dict[int | None, int]] = defaultdict(dict)
    for day, subject_id, seconds in db.execute(stmt).all():
        result[day][subject_id] = int(seconds or 0)
    return result


def subject_list(seconds: dict[int | None, int]) -> list[dict]:
    """{教科id: 秒} → 分の多い順のリスト（0分は除く）。"""
    items = [{"subject_id": sid, "minutes": to_minutes(sec)} for sid, sec in seconds.items()]
    return sorted((i for i in items if i["minutes"] > 0), key=lambda i: -i["minutes"])


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())  # 月曜日


def daily(db: Session, today: date, days: int) -> list[dict]:
    start = today - timedelta(days=days - 1)
    data = seconds_by_day_subject(db, start, today)
    out = []
    for i in range(days):  # 勉強しなかった日も 0 分として並べる（グラフに空白の日が見えるように）
        d = start + timedelta(days=i)
        subjects = subject_list(data.get(d, {}))
        out.append({"date": d, "total_minutes": sum(s["minutes"] for s in subjects), "subjects": subjects})
    return out


def weekly(db: Session, today: date, weeks: int) -> list[dict]:
    first = week_start(today) - timedelta(weeks=weeks - 1)
    data = seconds_by_day_subject(db, first, today)
    merged: dict[date, dict[int | None, int]] = defaultdict(lambda: defaultdict(int))
    for d, by_subject in data.items():
        for sid, sec in by_subject.items():
            merged[week_start(d)][sid] += sec
    out = []
    for i in range(weeks):
        w = first + timedelta(weeks=i)
        subjects = subject_list(merged.get(w, {}))
        out.append({"week_start": w, "total_minutes": sum(s["minutes"] for s in subjects), "subjects": subjects})
    return out


def by_subject(db: Session, today: date, days: int | None) -> list[dict]:
    stmt = (
        select(StudySession.subject_id, func.sum(StudySession.actual_seconds), func.count())
        .where(StudySession.study_date <= today)
        .group_by(StudySession.subject_id)
    )
    if days:
        stmt = stmt.where(StudySession.study_date >= today - timedelta(days=days - 1))
    rows = [
        {"subject_id": sid, "minutes": to_minutes(int(sec or 0)), "sessions": count}
        for sid, sec, count in db.execute(stmt).all()
    ]
    return sorted((r for r in rows if r["minutes"] > 0), key=lambda r: -r["minutes"])


def summary(db: Session, today: date) -> dict:
    data = seconds_by_day_subject(db, None, today)
    totals = {d: sum(v.values()) for d, v in data.items()}

    # 連続日数：今日まだ勉強していなくても、昨日まで続いていれば途切れていないとみなす
    streak = 0
    d = today if totals.get(today, 0) >= 60 else today - timedelta(days=1)
    while totals.get(d, 0) >= 60:
        streak += 1
        d -= timedelta(days=1)

    ws = week_start(today)
    today_subjects = subject_list(data.get(today, {}))
    count = db.scalar(select(func.count()).select_from(StudySession).where(StudySession.study_date <= today))
    return {
        "today_minutes": sum(s["minutes"] for s in today_subjects),
        "week_minutes": to_minutes(sum(sec for d, sec in totals.items() if ws <= d <= today)),
        "streak_days": streak,
        "total_minutes": to_minutes(sum(totals.values())),
        "session_count": count or 0,
        "today_subjects": today_subjects,
    }
