"""先生モード・添削モードの理解度評価（主張ごとの正誤判定）。

設計のポイント：
1. 小さなモデルに「全体で何点？」と聞くと判断がぶれやすい。そこで、学生の説明を
   「主張」に分解させ、主張ごとに 正しい / 誤り / 判定不能 を判定させる。
2. 点数は AI に決めさせず、判定結果から **プログラムで計算** する。
3. 出力の形は JSON Schema で固定し、受け取った値は Pydantic で検証する。
   失敗したら1回だけやり直し、それでもだめなら None（＝評価を記録しない）。
4. この判定結果を、解説を書くモデルに「事前チェック」として渡す。
   そうすると解説と評価が食い違わない（判定 → 解説 の順番にしている理由）。
"""

import logging
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.models import WeakPoint
from app.services.llm.base import ChatMessage, LLMClient, LLMError, ModelNotFoundError
from app.services.tutor.prompts import load_prompt

log = logging.getLogger(__name__)

MAX_CLAIMS = 8
MAX_MISSING = 3
MISSING_PENALTY = 5  # 足りない点1つにつき減点


class Claim(BaseModel):
    statement: str
    verdict: Literal["correct", "incorrect", "unclear"]
    correction: str = ""


class RawEvaluation(BaseModel):
    """AI が出力する形。

    項目の順番に意味がある。LLM は前から順に書いていくので、
    先に claims（主張ごとの判定）を書かせ、その後に全体の判断（confidence など）を書かせる。
    「評価できるか？」を最初に書かせると、中身を検討する前に結論を出してしまう。
    """

    claims: list[Claim] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"]
    resolved_weak_point_ids: list[int] = Field(default_factory=list)

    @field_validator("claims")
    @classmethod
    def _clean_claims(cls, claims: list[Claim]) -> list[Claim]:
        cleaned = []
        for c in claims:
            c.statement, c.correction = c.statement.strip(), c.correction.strip()
            if c.statement:  # 空の主張は捨てる（小さいモデルは空要素を出すことがある）
                cleaned.append(c)
        return cleaned[:MAX_CLAIMS]

    @field_validator("missing_points")
    @classmethod
    def _clean_missing(cls, items: list[str]) -> list[str]:
        return [s.strip() for s in items if s.strip()][:MAX_MISSING]


class Evaluation(RawEvaluation):
    """プログラムで点数などを計算して付け足したもの。画面と記録にはこちらを使う。"""

    evaluable: bool = False  # 判定できる主張が1つ以上あるか
    score: int = 0
    adjusted: int = 0  # 矛盾チェックで判定を直した数

    @property
    def misconceptions(self) -> list[str]:
        """誤りの主張を「苦手分野」として記録する文章にする。"""
        out = []
        for c in self.claims:
            if c.verdict == "incorrect":
                fix = f" → 正しくは：{c.correction}" if c.correction else ""
                out.append(f"「{c.statement}」{fix}"[:160])
        return out


def simplify_schema(schema: dict) -> dict:
    """Pydantic が作る JSON Schema を、Ollama が扱いやすい平らな形にする。

    Pydantic は入れ子の型を "$defs" と "$ref"（参照）で表し、"title" や "default" も付ける。
    Ollama はこれを文法（出力の制約）に変換するが、参照や余分な情報があると
    出力が崩れることが実験で分かったので、参照を展開し、不要な情報を取り除く。
    """
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {
                k: walk(v)
                for k, v in node.items()
                if k not in ("title", "default", "$defs", "description")
            }
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    out = walk(schema)
    # すべての項目を必須にする（省略されると検証で困るため）
    out["required"] = list(out.get("properties", {}).keys())
    claim = out["properties"]["claims"]["items"]
    claim["required"] = list(claim["properties"].keys())
    return out


# Ollama に渡す出力の形。Pydantic のモデルから作るので、検証ルールと形がずれない
EVALUATION_SCHEMA = simplify_schema(RawEvaluation.model_json_schema())


def _normalize(text: str) -> str:
    return "".join(text.split()).rstrip("。.")


def fix_contradictions(claims: list[Claim]) -> int:
    """AI の判定の矛盾をプログラムで直す（AI の出力を無条件に信用しない仕組み）。

    「誤り」としながら、訂正文の中に学生の主張がそのまま含まれている場合は、
    実際には正しいと判断している（別の主張の訂正を混ぜてしまった）とみなして「正しい」に直す。
    直した数を返す。
    """
    fixed = 0
    for c in claims:
        if c.verdict == "incorrect" and c.correction:
            stmt = _normalize(c.statement)
            if stmt and stmt in _normalize(c.correction):
                c.verdict, c.correction = "correct", ""
                fixed += 1
    return fixed


def compute_score(raw: RawEvaluation) -> int:
    """正しい主張の割合を基本点にし、足りない点の数だけ少し減点する。"""
    if not raw.claims:
        return 0
    correct = sum(c.verdict == "correct" for c in raw.claims)
    incorrect = sum(c.verdict == "incorrect" for c in raw.claims)
    unclear = sum(c.verdict == "unclear" for c in raw.claims)
    accuracy = correct / (correct + incorrect + unclear * 0.5) if correct + incorrect + unclear else 0
    score = accuracy * 100 - MISSING_PENALTY * len(raw.missing_points)
    return max(0, min(100, round(score)))


def analysis_for_prompt(ev: Evaluation) -> str:
    """解説を書くモデルに渡す「事前チェック」の文章。"""
    lines = ["# 採点担当による事前チェック（この判定と矛盾しないように返答すること）"]
    for c in ev.claims:
        if c.verdict == "correct":
            lines.append(f"- 正しい：「{c.statement}」")
        elif c.verdict == "incorrect":
            lines.append(f"- 誤り：「{c.statement}」→ 正しくは：{c.correction or '（要確認）'}")
        else:
            lines.append(f"- あいまい：「{c.statement}」{('→ ' + c.correction) if c.correction else ''}")
    if ev.missing_points:
        lines.append("- 足りない点：" + "／".join(ev.missing_points))
    lines.append(
        "※「伝わったこと」には「正しい」の主張だけを書き、誤りの主張をほめない。"
        "補足では、事前チェックに書かれていない新しい事実を断定しない。"
    )
    if ev.confidence == "low":
        lines.append("※この判定は確かさが低い。断定を避け、教科書での確認を促すこと。")
    return "\n".join(lines)


def build_evaluation_messages(
    *,
    subject_name: str | None,
    unit_name: str | None,
    weak_points: list[WeakPoint],
    previous_ai_message: str | None,
    student_text: str,
) -> list[ChatMessage]:
    topic = " / ".join(x for x in (subject_name, unit_name) if x) or "未指定（内容から判断）"
    weak = "\n".join(f"- id={w.id}: {w.description}" for w in weak_points) or "（なし）"
    parts = [f"# 教科・単元\n{topic}", f"# 過去のつまずき\n{weak}"]
    if previous_ai_message:
        parts.append(f"# 直前のAI家庭教師の発言（学生はこれに答えている可能性がある）\n{previous_ai_message[-1200:]}")
    parts.append(f"# 学生の説明・解答\n{student_text}")
    return [
        ChatMessage("system", load_prompt("evaluate")),
        ChatMessage("user", "\n\n".join(parts)),
    ]


async def evaluate(
    llm: LLMClient,
    model: str,
    *,
    subject_name: str | None,
    unit_name: str | None,
    weak_points: list[WeakPoint],
    previous_ai_message: str | None,
    student_text: str,
) -> Evaluation | None:
    messages = build_evaluation_messages(
        subject_name=subject_name,
        unit_name=unit_name,
        weak_points=weak_points,
        previous_ai_message=previous_ai_message,
        student_text=student_text,
    )
    for attempt in range(2):
        try:
            raw = RawEvaluation.model_validate(
                await llm.chat_json(model, messages, schema=EVALUATION_SCHEMA)
            )
        except ModelNotFoundError:
            raise  # やり直しても無駄なので、呼び出し側に任せる（別モデルで判定するなど）
        except (LLMError, ValidationError) as e:
            log.warning("evaluation failed (attempt %d): %s", attempt + 1, e)
            continue
        adjusted = fix_contradictions(raw.claims)
        # AI が存在しない id を返しても無視する
        allowed = {w.id for w in weak_points}
        raw.resolved_weak_point_ids = [i for i in raw.resolved_weak_point_ids if i in allowed]
        return Evaluation(
            **raw.model_dump(),
            evaluable=bool(raw.claims),  # 主張が1つもなければ評価できない
            score=compute_score(raw),
            adjusted=adjusted,
        )
    return None
