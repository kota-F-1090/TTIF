"""出題モード(高橋の TeacherEngine を Web から使う)のテスト。本物の Ollama は使わない。"""

import pytest

from app.main import app
from app.services.drill import service as drill
from app.services.drill.service import to_web_text
from app.services.llm.ollama_client import get_llm_client
from tests.fake_llm import FakeLLM
from tests.test_tutor import parse_sse
from tutor.teacher.evalset import PROBLEMS

DERIVATIVE = PROBLEMS["derivative"]  # 正解 9


class SchemaFake:
    """tutor 側の偽 LLM。呼ばれた順ではなく、求められた JSON の形で返答を決める。"""

    def __init__(self, verdict="correct", comment="よく考えられています。"):
        self.verdict = verdict
        self.comment = comment
        self.json_calls = 0

    def check(self):
        return None

    def chat_stream(self, messages, **options):
        yield self.comment

    def chat(self, messages, **options):
        return self.comment

    def chat_json(self, messages, schema, **options):
        self.json_calls += 1
        props = schema.get("properties", {})
        p = DERIVATIVE
        if "question" in props:  # 問題を作る
            return {"subject": p.subject, "unit": p.unit, "question": p.question, "answer": p.answer,
                    "answer_type": p.answer_type, "numeric_values": p.numeric_values,
                    "key_points": p.key_points, "hints": p.hints, "explanation": p.explanation,
                    "requires_explanation": p.requires_explanation}
        if "values" in props:  # 検算
            return {"values": p.numeric_values}
        if "verdict" in props:  # 採点
            return {"verdict": self.verdict, "confidence": "high", "misconception": "",
                    "weakness_tag": "合成関数の微分" if self.verdict != "correct" else "",
                    "explanation_quality": -1}
        if "reveals" in props:  # 答えの漏えい判定
            return {"reveals": False, "reason": ""}
        raise AssertionError(f"想定外の JSON: {list(props)}")


@pytest.fixture()
def tutor_llm(client, monkeypatch):
    fake = SchemaFake()
    monkeypatch.setattr(drill, "make_backend", lambda model: fake)
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM()
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture()
def topic(client):
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    unit = client.post(f"/api/subjects/{subject['id']}/units", json={"name": "微分"}).json()
    return subject, unit


def send(client, conv_id, **body):
    res = client.post(f"/api/conversations/{conv_id}/messages", json=body)
    assert res.status_code == 200, res.text
    return parse_sse(res.text)


def new_conv(client, subject, unit):
    return client.post(
        "/api/conversations", json={"mode": "drill", "subject_id": subject["id"], "unit_id": unit["id"]}
    ).json()["id"]


def assistant(events):
    return next(d for e, d in events if e == "assistant_message")


def test_drill_asks_problem_without_answer_and_records_score(client, tutor_llm, topic):
    subject, unit = topic
    cid = new_conv(client, subject, unit)
    body = {"mode": "drill", "subject_id": subject["id"], "unit_id": unit["id"]}

    first = assistant(send(client, cid, content="微分の練習をしたい", **body))
    assert DERIVATIVE.question in first["content"]
    assert not DERIVATIVE.leak_check(first["content"]).leaked  # 正解は見せない
    assert "/hint" not in first["content"]  # CLI のコマンドではなくボタンの案内にする
    assert first["meta"]["drill"]["problem_open"] is True

    reply = assistant(send(client, cid, content="9", **body))
    state = reply["meta"]["drill"]
    assert state["verdict"] == "correct"
    assert state["problem_score"] == 100.0
    assert state["result"]["recorded"] is True
    # newbranch 側の単元の理解度にも反映される
    units = client.get("/api/subjects").json()[0]["units"]
    assert units[0]["mastery"] is not None and units[0]["mastery"] > 50


def test_drill_hint_and_reveal_buttons(client, tutor_llm, topic):
    subject, unit = topic
    cid = new_conv(client, subject, unit)
    body = {"mode": "drill", "subject_id": subject["id"], "unit_id": unit["id"]}
    send(client, cid, content="微分", **body)

    hint = assistant(send(client, cid, content="ヒントをください", action="hint", **body))
    assert hint["content"].startswith("ヒント 1/")
    assert hint["meta"]["drill"]["hints_left"] == len(DERIVATIVE.hints) - 1

    shown = assistant(send(client, cid, content="解答を見せてください", action="answer", **body))
    assert "【解答】" in shown["content"]
    assert shown["meta"]["drill"]["problem_score"] == 0
    assert shown["meta"]["drill"]["problem_open"] is False


def test_drill_wrong_answer_records_weak_point(client, tutor_llm, topic):
    subject, unit = topic
    tutor_llm.verdict = "incorrect"
    cid = new_conv(client, subject, unit)
    body = {"mode": "drill", "subject_id": subject["id"], "unit_id": unit["id"]}
    send(client, cid, content="微分", **body)
    wrong = assistant(send(client, cid, content="12", **body))
    assert wrong["meta"]["drill"]["verdict"] == "incorrect"
    assert "9" not in wrong["content"].replace("ヒント", "")  # 不正解でも正解は出さない

    assistant(send(client, cid, content="次の問題をください", action="next", **body))
    weak = client.get("/api/weak-points").json()
    assert [w["description"] for w in weak] == ["合成関数の微分"]


def test_drill_rejects_hint_mode_actions(client, tutor_llm, topic):
    subject, unit = topic
    cid = new_conv(client, subject, unit)
    res = client.post(
        f"/api/conversations/{cid}/messages",
        json={"content": "x", "mode": "drill", "action": "next_hint"},
    )
    assert res.status_code == 400
    res = client.post(
        f"/api/conversations/{cid}/messages", json={"content": "x", "mode": "hint", "action": "next"}
    )
    assert res.status_code == 400


def test_to_web_text_replaces_cli_commands():
    text = to_web_text("判定: 不正解\nもう一度答えてみてください。(/hint でヒント 残り2つ)")
    assert "/hint" not in text and "「ヒント」ボタン" in text
    assert "  \n" in text
