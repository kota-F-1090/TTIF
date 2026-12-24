"""予定ごとの「具体的な学習内容」を書く。

- まず定型文（template_detail）で必ず埋めておく → AI がなくても計画は完成する
- そのあと AI が1日分ずつ、単元に合わせた具体的な内容に書き直す（write_day）
  AI が失敗したら、その日は定型文のまま残す
"""

import logging
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, Field, ValidationError

from app.services.llm.base import (
    ChatMessage,
    LLMClient,
    LLMError,
    LLMTimeoutError,
    LLMUnavailableError,
    ModelNotFoundError,
)
from app.services.tutor.prompts import load_prompt

log = logging.getLogger(__name__)

KIND_LABEL = {"learn": "学習", "practice": "演習", "review": "復習", "final": "直前復習"}

_TEMPLATES = {
    "learn": "「{title}」の要点を教科書・ノートで確認し、大事な用語や公式を自分の言葉でまとめる。",
    "practice": "「{title}」の問題を解き、間違えた問題は解き方を確認してから解き直す。",
    "review": "「{title}」を何も見ずに説明できるか確かめる。AI先生の「先生モード」で説明してみるのもおすすめ。",
    "final": "「{title}」の要点と、これまでに間違えた問題をまとめて見直す。",
}


def template_detail(kind: str, title: str, weak_points: list[str] | None = None) -> str:
    text = _TEMPLATES[kind].format(title=title)
    if weak_points:
        text += f"特に、以前つまずいた「{weak_points[0][:40]}」を確認する。"
    return text


# ---------------- AI による書き直し ----------------


class _Item(BaseModel):
    no: int
    detail: str


class _DayOutput(BaseModel):
    items: list[_Item]


# Ollama に渡す JSON Schema（$ref を使わない平らな形にしておく。tutor/evaluation.py と同じ理由）
DAY_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"no": {"type": "integer"}, "detail": {"type": "string"}},
                "required": ["no", "detail"],
            },
        }
    },
    "required": ["items"],
}

MIN_LEN, MAX_LEN = 10, 160


@dataclass
class TaskBrief:
    """AI に渡す予定1件分の情報。"""

    subject: str
    title: str
    kind: str
    minutes: int
    level: str  # 初級 / 標準 / 発展 / 未測定
    weak_points: list[str]


def build_day_messages(exam_name: str, day: date, days_left: int, tasks: list[TaskBrief]) -> list[ChatMessage]:
    lines = [
        f"テスト：{exam_name}（テストまであと{days_left}日）",
        f"日付：{day.month}月{day.day}日",
        "",
        "今日の予定：",
    ]
    for i, t in enumerate(tasks, 1):
        line = f"{i}. {t.subject}「{t.title}」｜{KIND_LABEL[t.kind]}｜{t.minutes}分｜理解度：{t.level}"
        if t.weak_points:
            line += "｜以前のつまずき：" + " / ".join(w[:50] for w in t.weak_points[:2])
        lines.append(line)
    lines.append("")
    lines.append(f"{len(tasks)}件すべてについて、no と detail を書いてください。")
    return [
        ChatMessage("system", load_prompt("plan_detail")),
        ChatMessage("user", "\n".join(lines)),
    ]


def _validate(data: dict, count: int) -> dict[int, str]:
    """AI の出力を確かめ、使えるものだけを {番号: 内容} で返す。"""
    parsed = _DayOutput.model_validate(data)
    result: dict[int, str] = {}
    for item in parsed.items:
        text = " ".join(item.detail.split())  # 改行や連続した空白をまとめる
        if 1 <= item.no <= count and MIN_LEN <= len(text) <= MAX_LEN and item.no not in result:
            result[item.no] = text
    return result


async def write_day(
    llm: LLMClient,
    model: str,
    exam_name: str,
    day: date,
    days_left: int,
    tasks: list[TaskBrief],
) -> dict[int, str]:
    """1日分の学習内容を AI に書かせる。番号（1始まり）→ 内容。

    形式が壊れていたら1回だけやり直す。接続できない・モデルがない場合は例外をそのまま上げる
    （続けても同じ結果になるので、呼び出し側で処理を止める）。
    """
    messages = build_day_messages(exam_name, day, days_left, tasks)
    last_error: Exception | None = None
    for _ in range(2):
        try:
            data = await llm.chat_json(model, messages, schema=DAY_SCHEMA, temperature=0.4)
            result = _validate(data, len(tasks))
            if result:
                return result
            last_error = ValueError("使える内容がありませんでした")
        except (LLMUnavailableError, LLMTimeoutError, ModelNotFoundError):
            raise  # 接続できない・時間切れ・モデルがない は、やり直しても同じなので上に伝える
        except (ValidationError, LLMError) as e:
            last_error = e  # 形式の崩れは、もう一度だけ試す
    log.warning("学習内容の生成に失敗: %s", last_error)
    return {}
