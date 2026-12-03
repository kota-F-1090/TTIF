from datetime import datetime, timedelta

import pytest

from app.main import app
from app.services.schedule.service import get_today

# このPCの地域の時刻で作る（集計は「その地域の日付」で行うため）
NOW = datetime.now().astimezone().replace(hour=20, minute=0, second=0, microsecond=0) - timedelta(days=1)
TODAY = NOW.date()


@pytest.fixture()
def today(client):
    app.dependency_overrides[get_today] = lambda: TODAY
    yield TODAY
    app.dependency_overrides.pop(get_today, None)


@pytest.fixture()
def subjects(client):
    math = client.post("/api/subjects", json={"name": "数学"}).json()
    eng = client.post("/api/subjects", json={"name": "英語"}).json()
    return math, eng


def record(client, subject_id=None, *, days_ago=0, minutes=25, plan_task_id=None, complete=False, hour=20):
    start = NOW.replace(hour=hour) - timedelta(days=days_ago)
    body = {
        "subject_id": subject_id,
        "plan_task_id": plan_task_id,
        "started_at": start.isoformat(),
        "ended_at": (start + timedelta(minutes=minutes + 5)).isoformat(),  # 5分は一時停止していた
        "planned_seconds": 25 * 60,
        "actual_seconds": minutes * 60,
        "complete_task": complete,
    }
    return client.post("/api/study-sessions", json=body)


def test_session_updates_plan_task_and_can_be_undone(client, today, subjects):
    math, eng = subjects
    exam = client.post(
        "/api/exams",
        json={
            "name": "小テスト",
            "exam_date": (TODAY + timedelta(days=7)).isoformat(),
            "daily_minutes": 60,
            "subjects": [{"subject_id": math["id"], "scope_text": "二次関数"}],
        },
    ).json()
    task = exam["tasks"][0]

    res = record(client, plan_task_id=task["id"], minutes=30, complete=True)
    assert res.status_code == 201, res.text
    saved = res.json()
    # 教科を選ばなくても、予定の教科で記録される
    assert saved["session"]["subject_id"] == math["id"]
    assert saved["session"]["study_date"] == TODAY.isoformat()
    assert saved["task"]["actual_minutes"] == 30 and saved["task"]["status"] == "done"

    detail = client.get(f"/api/exams/{exam['id']}").json()
    assert detail["progress"]["done_minutes"] == task["planned_minutes"]

    # 記録を消すと、予定に足した実績時間も戻る
    assert client.delete(f"/api/study-sessions/{saved['session']['id']}").status_code == 204
    task_after = next(t for t in client.get(f"/api/exams/{exam['id']}").json()["tasks"] if t["id"] == task["id"])
    assert task_after["actual_minutes"] == 0
    assert client.get("/api/study-sessions").json() == []


def test_session_validation(client, today, subjects):
    math, _ = subjects
    assert record(client, math["id"], minutes=0).status_code == 422  # 1分未満
    start = NOW
    base = {"subject_id": math["id"], "planned_seconds": 1500, "actual_seconds": 1500}
    bad_order = {**base, "started_at": start.isoformat(), "ended_at": (start - timedelta(minutes=1)).isoformat()}
    assert client.post("/api/study-sessions", json=bad_order).status_code == 422
    too_long = {**base, "started_at": start.isoformat(), "ended_at": (start + timedelta(minutes=10)).isoformat()}
    assert client.post("/api/study-sessions", json=too_long).status_code == 422  # 25分 > 10分の間
    naive = {**base, "started_at": "2026-12-01T10:00:00", "ended_at": "2026-12-01T11:00:00"}
    assert client.post("/api/study-sessions", json=naive).status_code == 422
    future = datetime.now().astimezone() + timedelta(hours=2)
    body = {**base, "started_at": future.isoformat(), "ended_at": (future + timedelta(minutes=30)).isoformat()}
    assert client.post("/api/study-sessions", json=body).status_code == 400
    assert record(client, 999).status_code == 404
    assert record(client, plan_task_id=999).status_code == 404


def test_stats(client, today, subjects):
    math, eng = subjects
    record(client, math["id"], days_ago=0, minutes=30)
    record(client, eng["id"], days_ago=0, minutes=20)
    record(client, math["id"], days_ago=0, minutes=10, hour=8)
    record(client, math["id"], days_ago=1, minutes=45)
    record(client, eng["id"], days_ago=2, minutes=25)
    record(client, None, days_ago=10, minutes=60)  # 教科なし

    summary = client.get("/api/stats/summary").json()
    assert summary["today_minutes"] == 60
    assert summary["streak_days"] == 3  # 今日・昨日・おととい
    assert summary["total_minutes"] == 190
    assert summary["session_count"] == 6
    assert summary["today_subjects"] == [
        {"subject_id": math["id"], "minutes": 40},
        {"subject_id": eng["id"], "minutes": 20},
    ]

    daily = client.get("/api/stats/daily?days=14").json()
    assert len(daily) == 14 and daily[-1]["date"] == TODAY.isoformat()
    assert [d["total_minutes"] for d in daily[-3:]] == [25, 45, 60]
    assert daily[-11]["subjects"] == [{"subject_id": None, "minutes": 60}]
    assert daily[0]["total_minutes"] == 0  # 勉強しなかった日も並ぶ

    weekly = client.get("/api/stats/weekly?weeks=8").json()
    assert len(weekly) == 8
    assert sum(w["total_minutes"] for w in weekly) == 190
    assert all(datetime.fromisoformat(w["week_start"]).weekday() == 0 for w in weekly)

    by_subject = client.get("/api/stats/subjects?days=7").json()
    assert [(s["subject_id"], s["minutes"], s["sessions"]) for s in by_subject] == [
        (math["id"], 85, 3),
        (eng["id"], 45, 2),
    ]
    assert len(client.get("/api/stats/subjects?days=0").json()) == 3

    # 教科を消しても記録は残り、「教科なし」として数える
    client.delete(f"/api/subjects/{eng['id']}")
    assert client.get("/api/stats/summary").json()["total_minutes"] == 190
    assert any(s["subject_id"] is None for s in client.get("/api/stats/subjects?days=7").json())

    # 今日まだ勉強していなくても、昨日まで続いていれば連続日数は途切れない
    app.dependency_overrides[get_today] = lambda: TODAY + timedelta(days=1)
    assert client.get("/api/stats/summary").json()["streak_days"] == 3
