import json

import pytest

from app.main import app
from app.services.learner.updater import next_mastery
from app.services.llm.ollama_client import get_llm_client
from app.services.llm.output_filter import ThinkFilter
from app.services.tutor.evaluation import (
    EVALUATION_SCHEMA,
    Claim,
    RawEvaluation,
    compute_score,
    fix_contradictions,
)
from tests.fake_llm import FakeLLM

GOOD_EVAL = {
    "evaluable": True,
    "claims": [
        {"statement": "光合成は葉緑体で行われる", "verdict": "correct", "correction": ""},
        {"statement": "光合成で酸素を吸収する", "verdict": "incorrect", "correction": "酸素は放出する"},
        {"statement": "", "verdict": "unclear", "correction": ""},  # 空の主張は捨てられる
    ],
    "missing_points": ["光エネルギーを使う点"],
    "confidence": "high",
    "resolved_weak_point_ids": [],
}


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


@pytest.fixture()
def fake(client):
    llm = FakeLLM(evaluation=GOOD_EVAL)
    app.dependency_overrides[get_llm_client] = lambda: llm
    yield llm
    app.dependency_overrides.clear()


@pytest.fixture()
def topic(client):
    subject = client.post("/api/subjects", json={"name": "理科"}).json()
    unit = client.post(f"/api/subjects/{subject['id']}/units", json={"name": "光合成"}).json()
    return subject, unit


def send(client, conv_id, **body):
    res = client.post(f"/api/conversations/{conv_id}/messages", json=body)
    assert res.status_code == 200, res.text
    return parse_sse(res.text)


def test_teach_mode_evaluates_first_then_explains_and_records(client, fake, topic):
    subject, unit = topic
    client.put("/api/settings", json={"eval_model": "qwen3:4b"})
    conv = client.post("/api/conversations", json={"mode": "teach"}).json()

    events = send(
        client,
        conv["id"],
        content="光合成は葉緑体で酸素を吸収する反応です",
        mode="teach",
        subject_id=subject["id"],
        unit_id=unit["id"],
    )
    names = [e for e, _ in events]
    # 判定 → 解説 の順に届く
    assert names[:3] == ["user_message", "evaluating", "evaluation"]
    assert names[3] == "delta"
    assert names[-2:] == ["assistant_message", "done"]

    evaluation = dict(events)["evaluation"]["evaluation"]
    assert len(evaluation["claims"]) == 2
    assert evaluation["score"] == 45  # 正しい1/誤り1 → 50点、足りない点1つで -5

    # 判定には qwen3（評価用モデル）、解説の文脈には判定結果が入る
    assert fake.json_calls[0][0] == "qwen3:4b"
    system_prompt = fake.stream_calls[0][0].content
    assert "事前チェック" in system_prompt and "誤り：「光合成で酸素を吸収する」" in system_prompt

    saved = dict(events)["assistant_message"]["meta"]["evaluation"]
    assert saved["result"]["mastery_after"] == 46.0  # 初回は 50 + (45-50)*0.8
    assert saved["result"]["new_weak_points"] == ["「光合成で酸素を吸収する」 → 正しくは：酸素は放出する"]

    detail = client.get(f"/api/conversations/{conv['id']}").json()
    assert detail["title"].startswith("光合成は")
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]

    summary = client.get(f"/api/learner/summary?subject_id={subject['id']}&unit_id={unit['id']}").json()
    assert summary["mastery"] == 46.0
    assert len(summary["weak_points"]) == 1

    # 2回目：同じ誤解は新規ではなく「繰り返し」として数えられる
    events = send(client, conv["id"], content="酸素を吸収します", mode="teach",
                  subject_id=subject["id"], unit_id=unit["id"])
    result = dict(events)["assistant_message"]["meta"]["evaluation"]["result"]
    assert result["repeated_weak_points"] and not result["new_weak_points"]
    wps = client.get(f"/api/weak-points?subject_id={subject['id']}").json()
    assert wps[0]["times_seen"] == 2

    # 2回目の文脈には、過去のつまずきと前回の会話が含まれている
    system_prompt = fake.stream_calls[-1][0].content
    assert "先生モード" in system_prompt
    assert "過去につまずいた内容" in system_prompt
    assert len(fake.stream_calls[-1]) == 4  # system + 前回の2件 + 今回


def test_broken_evaluation_is_not_recorded(client, fake, topic):
    subject, unit = topic
    fake.evaluation = {"evaluable": True, "claims": "壊れた値", "confidence": "high"}
    conv = client.post("/api/conversations", json={}).json()
    events = send(client, conv["id"], content="説明します", mode="teach",
                  subject_id=subject["id"], unit_id=unit["id"])
    assert "error" in dict(events)["evaluation"]["evaluation"]
    assert len(fake.json_calls) == 2  # 1回やり直している
    # 判定できなかったことを解説モデルに伝え、安易に「間違いなし」と言わせない
    assert "事前チェックを行えなかった" in fake.stream_calls[0][0].content
    summary = client.get(f"/api/learner/summary?subject_id={subject['id']}&unit_id={unit['id']}").json()
    assert summary["mastery"] is None


def test_missing_eval_model_falls_back_to_chat_model(client, fake, topic):
    subject, unit = topic
    client.put("/api/settings", json={"eval_model": "qwen3:4b"})
    fake.missing_models = {"qwen3:4b"}
    conv = client.post("/api/conversations", json={}).json()
    events = send(client, conv["id"], content="説明します", mode="teach",
                  subject_id=subject["id"], unit_id=unit["id"])
    evaluation = dict(events)["evaluation"]["evaluation"]
    assert [m for m, _ in fake.json_calls] == ["qwen3:4b", "gemma3:4b"]
    assert "gemma3:4b で判定しました" in evaluation["model_note"]


def test_failed_reply_does_not_record_evaluation(client, fake, topic):
    subject, unit = topic
    fake.fail = True
    conv = client.post("/api/conversations", json={}).json()
    events = send(client, conv["id"], content="説明します", mode="teach",
                  subject_id=subject["id"], unit_id=unit["id"])
    assert events[-1][0] == "error"
    summary = client.get(f"/api/learner/summary?subject_id={subject['id']}&unit_id={unit['id']}").json()
    assert summary["mastery"] is None and summary["weak_points"] == []


def test_llm_failure_removes_user_message(client, fake):
    fake.fail = True
    conv = client.post("/api/conversations", json={}).json()
    events = send(client, conv["id"], content="質問です", mode="question")
    assert events[-1][0] == "error"
    assert "removed_message_id" in events[-1][1]
    assert client.get(f"/api/conversations/{conv['id']}").json()["messages"] == []


def test_hint_stages(client, fake):
    conv = client.post("/api/conversations", json={"mode": "hint"}).json()
    stages = []
    for body in [
        {"content": "x^2=4 を解きたい"},
        {"content": "次のヒント", "action": "next_hint"},
        {"content": "x=2 ですか？"},
        {"content": "答え", "action": "reveal"},
        {"content": "次の問題です"},
    ]:
        events = send(client, conv["id"], mode="hint", **body)
        stages.append(dict(events)["assistant_message"]["meta"]["hint_stage"])
    assert stages == [1, 2, 2, 4, 1]
    assert "段階2" in fake.stream_calls[1][0].content


def test_question_mode_does_not_evaluate(client, fake):
    conv = client.post("/api/conversations", json={}).json()
    events = send(client, conv["id"], content="慣性とは？", mode="question")
    assert "evaluation" not in dict(events)
    assert fake.json_calls == []


def test_invalid_topic_and_action(client, fake, topic):
    subject, unit = topic
    other = client.post("/api/subjects", json={"name": "数学"}).json()
    conv = client.post("/api/conversations", json={}).json()
    url = f"/api/conversations/{conv['id']}/messages"
    res = client.post(url, json={"content": "a", "mode": "question", "subject_id": other["id"], "unit_id": unit["id"]})
    assert res.status_code == 400
    res = client.post(url, json={"content": "a", "mode": "question", "action": "reveal"})
    assert res.status_code == 400
    res = client.post(url, json={"content": "   ", "mode": "question"})
    assert res.status_code == 422


def test_schema_is_flat_for_ollama():
    text = json.dumps(EVALUATION_SCHEMA)
    assert "$ref" not in text and "$defs" not in text and "title" not in text
    # claims（主張ごとの判定）が全体の判断より先に来る
    assert list(EVALUATION_SCHEMA["properties"])[0] == "claims"


def test_fix_contradictions():
    claims = [
        Claim(statement="頂点は (2, -1) です", verdict="incorrect", correction="頂点は(2,-1)です。軸はx=2"),
        Claim(statement="軸は x=-2", verdict="incorrect", correction="軸は x=2"),
    ]
    assert fix_contradictions(claims) == 1
    assert [c.verdict for c in claims] == ["correct", "incorrect"]


def test_compute_score():
    def raw(verdicts, missing=0):
        return RawEvaluation(
            claims=[{"statement": f"s{i}", "verdict": v} for i, v in enumerate(verdicts)],
            missing_points=[f"m{i}" for i in range(missing)],
            confidence="high",
        )

    assert compute_score(raw(["correct", "correct"])) == 100
    assert compute_score(raw(["correct", "correct"], missing=3)) == 85
    assert compute_score(raw(["correct", "incorrect"])) == 50
    assert compute_score(raw(["incorrect"])) == 0
    assert compute_score(raw(["correct", "unclear"])) == 67


def test_think_filter_handles_split_tags():
    f = ThinkFilter()
    out = "".join(f.feed(c) for c in ["<thi", "nk>考え中", "…</th", "ink>\n答えは", "42です"]) + f.flush()
    assert out == "答えは42です"

    # 開始タグなしで思考し、</think> だけ出すモデル
    f = ThinkFilter(assume_thinking=True)
    assert f.feed("Okay, let me think.") == ""
    assert f.feed("</think>\n\n光合成は") == "光合成は"

    # 思考がないまま終わった場合は全文を返す
    f = ThinkFilter(assume_thinking=True)
    f.feed("ふつうの答え")
    assert f.flush() == "ふつうの答え"

    f = ThinkFilter()
    assert f.feed("ふつうの") + f.feed("答え") + f.flush() == "ふつうの答え"


def test_next_mastery():
    assert next_mastery(None, 100, 0.4) == 90.0
    assert next_mastery(50, 100, 0.4) == 70.0
    assert next_mastery(80, 0, 0.2) == 64.0
