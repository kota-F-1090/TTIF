import re
from collections import defaultdict
from datetime import date, timedelta

import pytest

from app.main import app
from app.services.llm.ollama_client import get_llm_client
from app.services.schedule.planner import (
    PlanItem,
    PlanSubject,
    day_capacity,
    final_day_count,
    make_plan,
    split_blocks,
)
from app.services.schedule.service import get_today, parse_scope
from tests.fake_llm import FakeLLM
from tests.test_tutor import parse_sse

TODAY = date(2026, 12, 3)


# ================= 計画アルゴリズム（DB なし） =================


def sample_subjects():
    return [
        PlanSubject(1, "数学", "weak", [PlanItem(i, 1, f"数{i}", "weak") for i in range(1, 5)]),
        PlanSubject(2, "英語", "normal", [PlanItem(10 + i, 2, f"英{i}", "normal") for i in range(1, 4)]),
        PlanSubject(3, "理科", "strong", [PlanItem(20 + i, 3, f"理{i}", "strong") for i in range(1, 4)]),
    ]


def by_day(tasks):
    days = defaultdict(list)
    for t in tasks:
        days[t.date].append(t)
    return days


@pytest.mark.parametrize("days,daily", [(14, 90), (10, 120), (30, 60), (5, 60), (2, 45), (1, 120)])
def test_plan_respects_daily_limits(days, daily):
    exam = TODAY + timedelta(days=days)
    result = make_plan(sample_subjects(), today=TODAY, exam_date=exam, daily_minutes=daily)
    for d, tasks in by_day(result.tasks).items():
        assert TODAY <= d < exam  # テスト当日以降には入れない
        last = d == exam - timedelta(days=1) and days > 1
        assert sum(t.minutes for t in tasks) <= day_capacity(daily, last)  # 15%の余裕を残す
        assert len({t.subject_id for t in tasks}) <= 3  # 1日3教科まで
        assert all(t.minutes >= 5 for t in tasks)


def test_weak_subjects_get_more_time_and_final_period_is_review():
    result = make_plan(sample_subjects(), today=TODAY, exam_date=TODAY + timedelta(days=14), daily_minutes=90)
    assert not result.warnings
    learn = defaultdict(int)
    for t in result.tasks:
        if t.kind in ("learn", "practice"):
            learn[t.subject_id] += t.minutes
    # 苦手（数学）の1単元あたりの時間 > 得意（理科）
    assert learn[1] / 4 > learn[3] / 3

    # 最後の約20%（14日 → 3日）は直前復習期
    final_days = {TODAY + timedelta(days=d) for d in range(11, 14)}
    assert final_day_count(14) == 3
    assert all(t.kind in ("final", "learn") for t in result.tasks if t.date in final_days)
    assert all(t.kind != "final" for t in result.tasks if t.date not in final_days)
    # どの教科も直前に最低1回は見直す
    assert {t.subject_id for t in result.tasks if t.kind == "final"} == {1, 2, 3}
    # 学習期の最後の日まで予定が空かない
    assert TODAY + timedelta(days=10) in by_day(result.tasks)


def test_spaced_review_comes_after_learning():
    result = make_plan(sample_subjects(), today=TODAY, exam_date=TODAY + timedelta(days=20), daily_minutes=90)
    last_learn = {}
    for t in result.tasks:
        if t.kind in ("learn", "practice"):
            last_learn[t.item_key] = t.date
    reviews = [t for t in result.tasks if t.kind == "review"]
    assert reviews
    for r in reviews:
        assert (r.date - last_learn[r.item_key]).days >= 2  # 学び終えた2〜3日後以降


def test_learning_is_spread_when_time_is_plenty():
    """時間に余裕があるときは、前半に詰め込まず毎日少しずつ進める。"""
    exam = TODAY + timedelta(days=30)
    result = make_plan(sample_subjects(), today=TODAY, exam_date=exam, daily_minutes=60)
    days = by_day(result.tasks)
    assert max(sum(t.minutes for t in ts) for ts in days.values()) <= day_capacity(60, False)
    assert len(days) >= 22  # 30日のうちほとんどの日に、何かしらの予定がある


def test_shortage_cuts_strong_first_and_warns():
    result = make_plan(sample_subjects(), today=TODAY, exam_date=TODAY + timedelta(days=4), daily_minutes=60)
    assert result.shortage_minutes > 0
    assert any("足りません" in w for w in result.warnings)
    # 苦手の数学から優先して時間を確保し、得意の理科から外す
    assert any("理科" in d for d in result.dropped)
    assert not any("数学「数1」" in d for d in result.dropped)
    assert result.tasks[0].subject_id == 1


def test_one_day_plan_and_replan_inputs():
    result = make_plan(sample_subjects(), today=TODAY, exam_date=TODAY + timedelta(days=1), daily_minutes=120)
    assert result.tasks and {t.date for t in result.tasks} == {TODAY}

    # 再計画：すでに勉強した単元は時間が減り、今日すでに使った時間の分だけ枠が減る
    subjects = sample_subjects()
    subjects[0].items[0].done_minutes = 90
    result = make_plan(
        subjects, today=TODAY, exam_date=TODAY + timedelta(days=10), daily_minutes=90, used_minutes={TODAY: 60}
    )
    assert not any(t.item_key == 1 and t.kind in ("learn", "practice") for t in result.tasks)
    assert sum(t.minutes for t in result.tasks if t.date == TODAY) <= day_capacity(90, False) - 60


def test_split_blocks_and_parse_scope():
    assert split_blocks(40) == [40]
    assert split_blocks(90) == [45, 45]
    assert all(25 <= b <= 50 for b in split_blocks(130))
    assert sum(split_blocks(130)) == 130
    assert parse_scope("・二次関数\n\n1. 三角比\n- 二次関数\n(2) 数列 ") == ["二次関数", "三角比", "数列"]


# ================= API =================


@pytest.fixture()
def today(client):
    state = {"value": TODAY}
    app.dependency_overrides[get_today] = lambda: state["value"]
    yield state
    app.dependency_overrides.pop(get_today, None)


@pytest.fixture()
def subjects(client):
    math = client.post("/api/subjects", json={"name": "数学", "self_rating": "weak"}).json()
    client.post(f"/api/subjects/{math['id']}/units", json={"name": "二次関数"})
    eng = client.post("/api/subjects", json={"name": "英語"}).json()
    return math, eng


def create_exam(client, math, eng, days=10, daily=90):
    res = client.post(
        "/api/exams",
        json={
            "name": "期末テスト",
            "exam_date": (TODAY + timedelta(days=days)).isoformat(),
            "daily_minutes": daily,
            "subjects": [
                {"subject_id": math["id"], "self_rating": "weak", "scope_text": "二次関数\n三角比"},
                {"subject_id": eng["id"], "scope_text": "関係代名詞\n仮定法\n分詞"},
            ],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_create_exam_builds_plan_and_links_units(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng)
    assert exam["days_left"] == 10
    assert exam["tasks"], "予定が作られていない"
    dates = {t["date"] for t in exam["tasks"]}
    assert min(dates) == TODAY.isoformat()
    assert max(dates) < (TODAY + timedelta(days=10)).isoformat()
    assert all(t["detail"] and t["detail_source"] == "template" for t in exam["tasks"])

    # 範囲の行は教科の単元と結びつく（既存の「二次関数」はそのまま、新しいものは単元として登録）
    subject_list = client.get("/api/subjects").json()
    # テストで選んだ「苦手」が教科の自己評価にも反映される
    assert subject_list[0]["self_rating"] == "weak"
    units = {u["name"]: u["id"] for u in subject_list[0]["units"]}
    assert set(units) == {"二次関数", "三角比"}
    items = exam["subjects"][0]["items"]
    assert [i["unit_id"] for i in items] == [units["二次関数"], units["三角比"]]
    assert any(t["unit_id"] == units["二次関数"] for t in exam["tasks"])

    listed = client.get("/api/exams").json()
    assert listed[0]["progress"]["planned_minutes"] > 0

    today_tasks = client.get("/api/plan-tasks").json()
    assert today_tasks and all(t["date"] == TODAY.isoformat() for t in today_tasks)
    assert today_tasks[0]["exam_name"] == "期末テスト"


def test_exam_validation(client, today, subjects):
    math, eng = subjects
    base = {"name": "小テスト", "daily_minutes": 60, "subjects": [{"subject_id": math["id"]}]}
    assert client.post("/api/exams", json={**base, "exam_date": TODAY.isoformat()}).status_code == 400
    assert client.post("/api/exams", json={**base, "exam_date": "2027-12-31"}).status_code == 400
    dup = {**base, "exam_date": "2026-12-10", "subjects": [{"subject_id": math["id"]}] * 2}
    assert client.post("/api/exams", json=dup).status_code == 400
    assert client.post("/api/exams", json={**base, "exam_date": "2026-12-10", "subjects": []}).status_code == 422
    assert client.post("/api/exams", json={**base, "exam_date": "2026-12-10", "daily_minutes": 5}).status_code == 422

    # 範囲が空なら、登録済みの単元を範囲にする
    res = client.post("/api/exams", json={**base, "exam_date": "2026-12-10"}).json()
    assert [i["title"] for i in res["subjects"][0]["items"]] == ["二次関数"]


def test_replan_after_falling_behind(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng)
    day1 = [t for t in exam["tasks"] if t["date"] == TODAY.isoformat()]
    done = day1[0]
    client.patch(f"/api/plan-tasks/{done['id']}", json={"status": "done"})

    # 2日後：1日目の残りと2日目の予定はやっていない → 遅れとして表示される
    today["value"] = TODAY + timedelta(days=2)
    before = client.get(f"/api/exams/{exam['id']}").json()
    assert before["progress"]["behind_count"] >= 1
    assert before["days_left"] == 8

    after = client.post(f"/api/exams/{exam['id']}/replan").json()
    assert after["progress"]["behind_count"] == 0
    tasks = after["tasks"]
    # 完了した予定は残り、やらなかった過去の予定は「繰り越し」になる
    assert any(t["id"] == done["id"] and t["status"] == "done" for t in tasks)
    carried = [t for t in tasks if t["carried_over"]]
    assert carried and all(t["date"] < today["value"].isoformat() for t in carried)
    # 新しい予定は今日から
    future = [t for t in tasks if t["status"] == "todo"]
    assert min(t["date"] for t in future) == today["value"].isoformat()
    # 繰り越した単元も、今日以降の予定に入っている
    assert {t["scope_item_id"] for t in carried} <= {t["scope_item_id"] for t in future}


def test_update_exam_replans(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng, days=10, daily=90)
    res = client.patch(f"/api/exams/{exam['id']}", json={"daily_minutes": 30}).json()
    per_day = defaultdict(int)
    for t in res["tasks"]:
        per_day[t["date"]] += t["planned_minutes"]
    assert max(per_day.values()) <= 25  # 30分 × 0.85 → 25分
    assert any("足りません" in w for w in res["warnings"])
    assert client.patch(f"/api/exams/{exam['id']}", json={"exam_date": "2026-12-01"}).status_code == 400


def test_task_update_and_delete(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng)
    task = exam["tasks"][0]
    res = client.patch(f"/api/plan-tasks/{task['id']}", json={"status": "done", "actual_minutes": 40}).json()
    assert res["status"] == "done" and res["actual_minutes"] == 40
    detail = client.get(f"/api/exams/{exam['id']}").json()
    assert detail["progress"]["done_minutes"] == task["planned_minutes"]
    assert client.patch("/api/plan-tasks/9999", json={"status": "done"}).status_code == 404
    assert client.delete(f"/api/exams/{exam['id']}").status_code == 204
    assert client.get("/api/plan-tasks").json() == []


# ================= AI による学習内容 =================


def fake_detail(messages):
    count = len(re.findall(r"^\d+\. ", messages[-1].content, flags=re.M))
    items = [{"no": i, "detail": f"例題を{i}問解いて、途中式を確認する。"} for i in range(1, count + 1)]
    items.append({"no": 99, "detail": "存在しない番号は無視される"})
    return {"items": items}


def test_ai_writes_details_day_by_day(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng)
    llm = FakeLLM(plan_detail=fake_detail)
    app.dependency_overrides[get_llm_client] = lambda: llm
    try:
        res = client.post(f"/api/exams/{exam['id']}/details?days=2")
        events = parse_sse(res.text)
    finally:
        app.dependency_overrides.pop(get_llm_client, None)

    names = [e for e, _ in events]
    assert names == ["start", "day", "day", "done"]
    assert events[0][1]["total"] == 2
    day_tasks = events[1][1]["tasks"]
    assert all(t["detail_source"] == "ai" for t in day_tasks)
    assert day_tasks[0]["detail"].startswith("例題を1問")
    # AI への入力には、単元・種類・時間・説明レベルが入る
    prompt = llm.json_calls[0][1][-1].content
    assert "数学「二次関数」" in prompt and "理解度：初級" in prompt

    detail = client.get(f"/api/exams/{exam['id']}").json()
    written = {t["date"] for t in detail["tasks"] if t["detail_source"] == "ai"}
    assert len(written) == 2
    assert detail["progress"]["template_days"] == len({t["date"] for t in detail["tasks"]}) - 2

    # 組み直しても、AI が書いた内容は同じ単元・種類の予定で使い回す
    ai_before = sorted(t["detail"] for t in detail["tasks"] if t["detail_source"] == "ai")
    replanned = client.post(f"/api/exams/{exam['id']}/replan").json()
    assert sorted(t["detail"] for t in replanned["tasks"] if t["detail_source"] == "ai") == ai_before


def test_ai_failure_keeps_template(client, today, subjects):
    math, eng = subjects
    exam = create_exam(client, math, eng)

    # 形式が壊れた出力 → その日は定型文のまま（1回やり直す）
    llm = FakeLLM(plan_detail={"items": [{"no": 1, "detail": "短い"}]})
    app.dependency_overrides[get_llm_client] = lambda: llm
    events = parse_sse(client.post(f"/api/exams/{exam['id']}/details?days=1").text)
    assert events[1][0] == "day" and events[1][1]["ok"] is False
    assert len(llm.json_calls) == 2

    # 接続できない → エラーを送って止める
    llm = FakeLLM(fail=True)
    app.dependency_overrides[get_llm_client] = lambda: llm
    events = parse_sse(client.post(f"/api/exams/{exam['id']}/details?days=3").text)
    app.dependency_overrides.pop(get_llm_client, None)
    assert [e for e, _ in events] == ["start", "error"]
    assert "Ollama" in events[1][1]["message"]
    detail = client.get(f"/api/exams/{exam['id']}").json()
    assert all(t["detail_source"] == "template" for t in detail["tasks"])
