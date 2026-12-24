"""先生モードの採点。会話の生成とは別の処理として行う。

採点の順番:
1. ルール(プログラム)で判定できるものを先に判定する
   - 空・記号だけ → unclear
   - 「分からない」など → dont_know
   - 数値問題 → 学習者の答えの数値と正解の数値を比べる
2. LLM の採点(正解と採点ポイントを渡す。会話の LLM とは別の呼び出し)
3. 両方を合わせて、判定と「自信(confidence)」を決める
   - 数値のルール判定があれば、それを優先する(LLM と食い違えば自信を下げる)
   - LLM だけの判定は、自信を最大でも medium にする(AI の採点をそのまま確定しない)
   - 問題の正解を検証できなかった場合は、自信を low にする
"""
import re
from dataclasses import dataclass, field

from ..llm import LLMBackend, LLMError
from .problem import Problem
from .textnorm import compact, extract_numbers, same_number

VERDICTS = ("correct", "partial", "incorrect", "dont_know", "off_topic", "unclear")
VERDICT_LABELS = {
    "correct": "正解", "partial": "おしい", "incorrect": "不正解", "dont_know": "分からない",
    "off_topic": "問題と関係のない答え", "unclear": "答えが読み取れない", "ungraded": "採点できなかった",
}
CONFIDENCE_ORDER = ("low", "medium", "high")

_DONT_KNOW = ("わから", "分から", "わかりま", "分かりま", "判りま", "わかん", "分かん", "知らない", "しらない",
              "知りません", "不明", "さっぱり",
              "idk", "idontknow", "dontknow", "noidea", "パス")
_MEANINGFUL = re.compile(r"[0-9A-Za-zぁ-んァ-ヶ一-龯]")


@dataclass
class Attempt:
    answer: str
    verdict: str           # VERDICTS のどれか、または "ungraded"(採点失敗。点数に数えない)
    confidence: str        # high / medium / low
    graded_by: str         # rule / llm / rule+llm / none
    explanation_quality: int | None = None  # 0〜2。説明を求める問題のときだけ
    misconception: str = ""                 # つまずきの見立て(正解は含めない)
    weakness: str = ""                      # 苦手分野として記録する短い名前
    hints_before: int = 0                   # この回答の前に使ったヒントの数
    disputed: bool = False                  # 学習者が異議を申し立てた(点数に数えない)
    id: int | None = None
    raw: dict = field(default_factory=dict)

    @property
    def counted(self) -> bool:
        return self.verdict in VERDICTS and not self.disputed


GRADER_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["correct", "partial", "incorrect", "off_topic", "unclear"]},
        "explanation_quality": {"type": "integer", "minimum": -1, "maximum": 2},
        "misconception": {"type": "string"},
        "weakness_tag": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["verdict", "explanation_quality", "misconception", "weakness_tag", "confidence"],
}

GRADER_PROMPT = """あなたは厳格で公平な採点者です。問題・正解・採点ポイントをもとに、学習者の答えを判定します。

verdict:
- correct: 正解と意味が同じ(言い回しや表記の違いは問わない。英文和訳は自然な言い換えも正解)
- partial: 方向は合っているが、不完全・一部に誤りがある
- incorrect: 間違っている
- off_topic: 問題と関係のない答え
- unclear: 記号の羅列などで、答えとして意味が読み取れない

explanation_quality: 「説明を求める問題」のときだけ、説明の正確さを 0(不正確)/1(一部不足)/2(正確)で付ける。それ以外は -1。
misconception: 学習者がどこでつまずいたかを1文で書く。正解の値・語句・式は絶対に書かない。正解なら空文字。
weakness_tag: つまずいた知識や技能の名前を、15文字以内の名詞で書く(例: 「平方完成」「不規則動詞の過去形」)。正解なら空文字。
confidence: 判定に自信があれば high、迷う点があれば medium、正解そのものが疑わしい・答えが曖昧なら low。"""


def is_dont_know(text: str) -> bool:
    c = compact(text)
    if any(ch.isdigit() for ch in c) or len(c) > 15:
        return False
    return any(p in c for p in _DONT_KNOW)


def rule_numeric_verdict(problem: Problem, answer: str) -> str | None:
    """数値問題なら、数値の一致で判定する。判定できなければ None。"""
    if problem.answer_type != "numeric" or not problem.numeric_values:
        return None
    got = extract_numbers(answer)
    if not got:
        return None
    expected = problem.numeric_values
    remaining = list(got)
    matched = 0
    for e in expected:
        hit = next((g for g in remaining if same_number(g, e)), None)
        if hit is not None:
            remaining.remove(hit)
            matched += 1
    if matched == len(expected):
        # 途中式を書いた場合も考え、最後に書いた数値が正解と一致していれば正解とする
        tail = got[-len(expected):]
        tail_ok = all(any(same_number(t, e) for e in expected) for t in tail)
        return "correct" if tail_ok else "partial"
    return "partial" if matched > 0 else "incorrect"


def _lower(conf: str, steps: int = 1) -> str:
    return CONFIDENCE_ORDER[max(0, CONFIDENCE_ORDER.index(conf) - steps)]


def _cap(conf: str, cap: str) -> str:
    return CONFIDENCE_ORDER[min(CONFIDENCE_ORDER.index(conf), CONFIDENCE_ORDER.index(cap))]


def llm_grade(backend: LLMBackend, problem: Problem, answer: str, retries: int = 1) -> dict | None:
    lines = [
        f"問題: {problem.question}",
        f"正解: {problem.answer}",
        f"採点ポイント: {' / '.join(problem.key_points) or 'なし'}",
        f"説明を求める問題: {'はい' if problem.requires_explanation else 'いいえ'}",
        f"学習者の答え: {answer}",
    ]
    messages = [{"role": "system", "content": GRADER_PROMPT}, {"role": "user", "content": "\n".join(lines)}]
    for _ in range(retries + 1):
        try:
            data = backend.chat_json(messages, GRADER_SCHEMA, temperature=0)
        except LLMError:
            continue
        if data.get("verdict") in GRADER_SCHEMA["properties"]["verdict"]["enum"]:
            return data
    return None


def grade_answer(backend: LLMBackend, problem: Problem, answer: str) -> Attempt:
    hints_before = problem.hints_used
    if not _MEANINGFUL.search(answer):
        return Attempt(answer, "unclear", "high", "rule", hints_before=hints_before)
    if is_dont_know(answer):
        return Attempt(answer, "dont_know", "high", "rule", hints_before=hints_before)

    rule = rule_numeric_verdict(problem, answer)
    need_llm = rule is None or rule != "correct" or problem.requires_explanation
    data = llm_grade(backend, problem, answer) if need_llm else None

    if rule is not None:
        verdict, graded_by = rule, "rule" if data is None else "rule+llm"
        confidence = "high" if problem.verified else "medium"
        if data is not None and data["verdict"] != rule:
            confidence = _lower(confidence)  # LLM と食い違う → 確定させずに自信を下げる
    elif data is not None:
        verdict, graded_by = data["verdict"], "llm"
        confidence = _cap(data.get("confidence") if data.get("confidence") in CONFIDENCE_ORDER else "low", "medium")
    else:
        return Attempt(answer, "ungraded", "low", "none", hints_before=hints_before)

    if problem.verified is False:
        confidence = "low"

    quality = None
    if problem.requires_explanation and data is not None:
        q = data.get("explanation_quality")
        if isinstance(q, int) and not isinstance(q, bool) and 0 <= q <= 2:
            quality = q

    misconception = ""
    if data is not None and verdict != "correct" and isinstance(data.get("misconception"), str):
        text = data["misconception"].strip()[:120]
        if text and not problem.leak_check(text, answer).leaked:  # 正解を含む見立ては使わない
            misconception = text

    weakness = ""
    if data is not None and verdict != "correct" and isinstance(data.get("weakness_tag"), str):
        tag = data["weakness_tag"].strip()
        if 0 < len(tag) <= 20 and not problem.leak_check(tag, answer).leaked:
            weakness = tag

    return Attempt(answer, verdict, confidence, graded_by, explanation_quality=quality,
                   misconception=misconception, weakness=weakness, hints_before=hints_before, raw=data or {})
