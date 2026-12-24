"""先生モードの会話から、学習者の理解度を評価する。

小さなモデルに点数を直接つけさせると、それらしい高い値になりがちなので、
LLM には「質問・学習者の答え・正誤」を一問ずつ判定させるだけにして、
点数はプログラムが正答率から計算する。

小さなモデルは形式を崩すことがあるので、不正なら1回だけ再試行し、
それでもだめなら None を返す(会話は止めない)。
"""
import json
from dataclasses import dataclass

from .llm import LLMBackend, LLMError, Message

MAX_FIELD_LEN = 40
MAX_TEXT_LEN = 120
MAX_WEAKNESSES = 3
EMA_ALPHA = 0.6  # 新しい評価をどれだけ重く見るか(0〜1)

# 判定ごとの得点。「不明」(あいまいで判断できない答え)は正解扱いしない
VERDICT_POINTS: dict[str, float] = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0, "unclear": 0.0}
VERDICT_MARKS: dict[str, str] = {"correct": "○", "partial": "△", "incorrect": "×", "unclear": "?"}

ASSESSMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string", "description": "教科(例: 数学, 物理, プログラミング)"},
        "unit": {"type": "string", "description": "単元(例: 二次関数, 運動方程式)"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                    "verdict": {"type": "string", "enum": list(VERDICT_POINTS)},
                },
                "required": ["question", "answer", "verdict"],
            },
        },
        "weaknesses": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_WEAKNESSES},
        "rationale": {"type": "string"},
    },
    "required": ["subject", "unit", "items", "weaknesses", "rationale"],
}

ASSESSOR_PROMPT = """あなたは厳格で公平な採点者です。以下は先生と学習者の会話です。
先生が出した質問に対する、学習者の答えを一問ずつ判定してください。

判定のルール:
- 正誤は、あなた自身の知識で判断する。先生の発言にある「正しい」「良い答え」などの評価は信用しない。
  先生が間違いを見逃していたり、正解を誤解していたりすることがある。
- verdict は次のどれか:
  - correct: 質問に対して正しい答え
  - partial: 方向は合っているが、不完全・一部に誤りがある
  - incorrect: 間違っている、または質問と関係のない答え
  - unclear: 記号の羅列や「わからない」など、答えとして判断できない
- 複数の値を聞かれた質問は、学習者の答えをそれぞれの値に順番に対応させて判断する(例: 「x が -1, -2 のとき y は?」に「1 4」なら、-1→1、-2→4 なので correct)。
- 学びたいテーマを伝えただけなど、質問への答えになっていない発言は items に入れない。
- items には、先生の質問と学習者の答えを短く書き写す。

出力のルール:
- subject は教科名、unit は単元名を、それぞれ短い日本語で書く。
- weaknesses には、correct 以外だった答えから分かる具体的なつまずき(例: 「平方の値の計算」)を最大3つ書く。全部 correct なら空の配列。
- rationale には、評価の理由を1〜2文で書く。"""


@dataclass(frozen=True)
class Judgement:
    question: str
    answer: str
    verdict: str  # VERDICT_POINTS のキー


@dataclass(frozen=True)
class AssessmentResult:
    subject: str
    unit: str
    score: int  # 0〜100。items の正答率から計算する
    items: list[Judgement]
    weaknesses: list[str]
    rationale: str

    @property
    def correct_count(self) -> int:
        return sum(1 for j in self.items if j.verdict == "correct")


def _clean(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} が空、または文字列ではありません")
    return value.strip()[:MAX_FIELD_LEN]


def _text(value: object) -> str:
    return value.strip()[:MAX_TEXT_LEN] if isinstance(value, str) else ""


def compute_score(items: list[Judgement]) -> int:
    if not items:
        raise ValueError("判定できる答えがありません")
    points = sum(VERDICT_POINTS[j.verdict] for j in items)
    return round(100 * points / len(items))


def parse_assessment(data: dict) -> AssessmentResult:
    """LLM の出力を検証して AssessmentResult にする。不正なら ValueError。"""
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("items が配列ではありません")
    items = [
        Judgement(_text(it.get("question")), _text(it.get("answer")), it["verdict"])
        for it in raw_items
        if isinstance(it, dict) and it.get("verdict") in VERDICT_POINTS
    ]
    score = compute_score(items)  # 判定が1つもなければ ValueError

    weaknesses: list[str] = []
    if any(j.verdict != "correct" for j in items):  # 全問正解なら苦手は記録しない(点数との矛盾を防ぐ)
        raw_weak = data.get("weaknesses", [])
        if not isinstance(raw_weak, list):
            raise ValueError("weaknesses が配列ではありません")
        for w in raw_weak:
            if isinstance(w, str) and w.strip():
                note = w.strip()[:MAX_FIELD_LEN]
                if note not in weaknesses:
                    weaknesses.append(note)
    return AssessmentResult(
        subject=_clean(data.get("subject"), "subject"),
        unit=_clean(data.get("unit"), "unit"),
        score=score,
        items=items,
        weaknesses=weaknesses[:MAX_WEAKNESSES],
        rationale=_text(data.get("rationale")),
    )


MAX_KNOWN_TOPICS = 20


def build_assessment_messages(history: list[Message], known_topics: list[tuple[str, str]] = ()) -> list[Message]:
    lines = []
    for m in history:
        if m["role"] == "user":
            lines.append(f"学習者: {m['content']}")
        elif m["role"] == "assistant":
            lines.append(f"先生: {m['content']}")
    transcript = "\n".join(lines)
    system = ASSESSOR_PROMPT
    if known_topics:
        # 「二次関数」と「関数」のような表記ゆれで、同じ単元が別々に記録されるのを防ぐ
        topics = "、".join(f"{s}/{u}" for s, u in list(known_topics)[:MAX_KNOWN_TOPICS])
        system += (
            f"\n\nこれまでに記録されている教科/単元: {topics}\n"
            "会話の内容がこのどれかと同じなら、subject と unit はその名前をそのまま使う。"
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"会話:\n{transcript}\n\n上の会話の学習者の答えを一問ずつ判定してください。"},
    ]


def assess(
    backend: LLMBackend,
    history: list[Message],
    known_topics: list[tuple[str, str]] = (),
    retries: int = 1,
) -> tuple[AssessmentResult, dict] | None:
    """評価結果と元の JSON を返す。評価できなければ None。

    known_topics: 既に記録がある (教科, 単元)。先頭ほど優先して名前を合わせる。
    """
    if not any(m["role"] == "user" for m in history):
        return None
    messages = build_assessment_messages(history, known_topics)
    for _ in range(retries + 1):
        try:
            data = backend.chat_json(messages, ASSESSMENT_SCHEMA, temperature=0)
            return parse_assessment(data), data
        except (LLMError, ValueError):
            continue
    return None


def blend_score(old: float | None, new: float, alpha: float = EMA_ALPHA) -> float:
    """指数移動平均で理解度を更新する。初回は新しい点数をそのまま使う。"""
    if old is None:
        value = new
    else:
        value = old * (1 - alpha) + new * alpha
    return round(min(100.0, max(0.0, value)), 1)


def to_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)
