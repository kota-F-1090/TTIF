"""先生モードの問題: 生成・検証・データ構造。

問題を作るときに、正解・採点ポイント・段階ヒント・解説も一緒に作る。
正解と解説は学習者に見せず、採点にだけ使う(/answer で解答を求められたときだけ表示)。
"""
import re
from dataclasses import dataclass, field

from ..llm import LLMBackend, LLMError
from .leak import LeakReport, detect_leak
from .textnorm import base_normalize, compact, extract_numbers, same_number

MAX_HINTS = 3
MAX_GENERATION_TRIES = 3
GENERIC_HINTS = [
    "問題文の条件を一つずつ書き出して、何を求めるのかを確認しましょう。",
    "この単元で使う基本の公式や考え方を思い出してみましょう。",
    "途中の考えを一行ずつ書いて、どこで迷っているかを確かめましょう。",
]


@dataclass
class Problem:
    subject: str
    unit: str
    topic: str            # 学習者が伝えた学びたい内容
    question: str
    answer: str           # 学習者には見せない
    answer_type: str      # "numeric" | "text"
    numeric_values: list[float]
    key_points: list[str]
    hints: list[str]
    explanation: str      # 学習者には見せない(/answer のときだけ)
    requires_explanation: bool
    difficulty: int       # 1〜3
    verified: bool | None = None  # 数値問題を別の呼び出しで解き直して一致したか(None は未検証)
    id: int | None = None
    status: str = "open"  # open / solved / revealed / skipped
    hints_used: int = 0
    attempts: list = field(default_factory=list)  # grading.Attempt のリスト

    def leak_check(self, text: str, learner_answer: str = "") -> LeakReport:
        return detect_leak(text, answer=self.answer, numeric_values=self.numeric_values,
                           question=self.question, learner_answer=learner_answer)


PROBLEM_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "unit": {"type": "string"},
        "question": {"type": "string"},
        "answer": {"type": "string"},
        "answer_type": {"type": "string", "enum": ["numeric", "text"]},
        "numeric_values": {"type": "array", "items": {"type": "number"}},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "hints": {"type": "array", "items": {"type": "string"}},
        "explanation": {"type": "string"},
        "requires_explanation": {"type": "boolean"},
    },
    "required": ["subject", "unit", "question", "answer", "answer_type", "numeric_values",
                 "key_points", "hints", "explanation", "requires_explanation"],
}

GENERATOR_PROMPT = """あなたは経験豊富な教材作成者です。学習者に出す問題を1つだけ作ります。

作り方のルール:
- 学習者が学びたい内容(単元)の範囲から外れない問題にする。
- 問題文だけで解ける、答えが1つに決まる問題にする。
- 答えは短く書ける形にする(数値、短い語句、1〜2文の説明のいずれか)。
- answer には、この問題の最終的な答えそのもの(具体的な値・語句・文)を書く。
  公式や一般的な解き方を answer に書いてはいけない(例: 「-b/(2a)」ではなく「2」)。
- answer は、学習者が書くべき答えと同じ言語・形式で書く。
  英文を日本語に訳す問題なら answer は日本語の訳文、日本語を英語にする問題なら answer は英文にする。
- 数値の答えなら answer_type は "numeric" にし、numeric_values に答えの数値を順に入れる。
  それ以外は answer_type を "text" にし、numeric_values は空の配列にする。
- 解が2つ以上ある問題(二次方程式など)では、answer にすべての解を書き(例: 「x = 2, 3」)、
  numeric_values にもすべての解を入れる。問題文を作ったら、答えを式に代入して確かめる。
- key_points には、正解と判断するために必要なポイントを1〜3個書く。
- hints には、段階的なヒントを3つ書く(1つ目は考え方の方向、2つ目は最初の一歩、3つ目は答えの直前まで)。
  ヒントには答えそのものや答えの数値を絶対に書かない。
- explanation には、解き方の解説を2〜4文で書く。
- 理由や説明を答えさせる問題なら requires_explanation を true にする。
- subject は「数学」「物理」「化学」「生物」「英語」「国語」「情報」などの教科名だけを書く(単元名を入れない)。
- unit は単元名を短い日本語で書く(例: 二次関数、微分積分、電気回路、文法、英文解釈)。
- 計算は必ず検算してから answer に書く。"""

SOLVER_SCHEMA = {
    "type": "object",
    "properties": {"values": {"type": "array", "items": {"type": "number"}}},
    "required": ["values"],
}
SOLVER_PROMPT = """次の問題を解いてください。途中の考えは書かず、最終的な答えの数値だけを values に順に入れてください。"""

ANSWER_CHECK_SCHEMA = {
    "type": "object",
    "properties": {"valid": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["valid", "reason"],
}
ANSWER_CHECK_PROMPT = """あなたは教材の校閲者です。問題と、用意された正解の組を確認します。
次のすべてを満たすときだけ valid を true にしてください。
- 正解が、問題に対する具体的な答えになっている(「〜を日本語で表したもの」のような説明や、答え方の説明ではない)
- 正解の内容が正しい
- 問題が求めている形(訳文なら日本語の文、語なら語)になっている"""
TEXT_SOLVER_SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}
TEXT_SOLVER_PROMPT = """次の問題を解き、学習者が書くべき模範解答そのものだけを answer に書いてください。
説明や「〜を書く」のような答え方の説明は書かないでください。訳す問題なら、訳した文だけを書いてください。"""
GENERATION_TEMPERATURES = (0.7, 0.9, 1.0)  # 作り直すたびに少し上げて、同じ問題ばかりになるのを避ける
_TERM_RE = re.compile(r"[一-龯々]+|[ァ-ヶー]+|[a-z]+")

# 前に出した問題の文を指示に入れると、小さなモデルはそれを写してしまう(実機で確認)。
# そのため問題文は渡さず、「何問目か」と題材のヒントで変化をつけ、重複はプログラムで弾く。
THEME_HINTS = ("日常生活", "学校", "スポーツ", "自然や天気", "科学や技術", "旅行", "食べ物", "仕事や社会")
DIFFICULTY_TEXT = {1: "基本(定義や公式をそのまま使う)", 2: "標準(2〜3段階の手順が必要)", 3: "応用(考え方を組み合わせる)"}


def _clean_list(value: object, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for v in value:
        if isinstance(v, str) and v.strip() and v.strip() not in out:
            out.append(v.strip())
    return out[:limit]


def parse_problem(data: dict, *, topic: str, difficulty: int) -> Problem:
    """生成結果を検証して Problem にする。不正なら ValueError。"""
    def req(key: str) -> str:
        v = data.get(key)
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"{key} が空です")
        return v.strip()

    question, answer = req("question"), req("answer")
    answer_type = data.get("answer_type") if data.get("answer_type") in ("numeric", "text") else "text"
    numeric_values: list[float] = []
    if answer_type == "numeric":
        # 表示する answer と食い違わないよう、answer から取り出した数値を優先する
        numeric_values = extract_numbers(answer) or [
            float(v) for v in data.get("numeric_values") or [] if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        if not numeric_values:
            answer_type = "text"

    problem = Problem(
        subject=req("subject")[:40], unit=req("unit")[:40], topic=topic, question=question, answer=answer,
        answer_type=answer_type, numeric_values=numeric_values,
        key_points=_clean_list(data.get("key_points"), 3),
        hints=[], explanation=data.get("explanation", "").strip() if isinstance(data.get("explanation"), str) else "",
        requires_explanation=data.get("requires_explanation") is True,
        difficulty=min(3, max(1, difficulty)),
    )
    # 答えを含んでしまったヒントは捨て、足りない分は汎用ヒントで補う
    hints = [h for h in _clean_list(data.get("hints"), MAX_HINTS) if not problem.leak_check(h).leaked]
    problem.hints = hints + GENERIC_HINTS[len(hints):MAX_HINTS]
    return problem


def build_generation_messages(*, topic: str, difficulty: int, level_text: str, avoid: list[str],
                              known_topics: list[tuple[str, str]], weaknesses: list[str],
                              variation: int = 0) -> list[dict]:
    lines = [f"学習者が学びたい内容: {topic}", f"難易度: {DIFFICULTY_TEXT[min(3, max(1, difficulty))]}",
             f"学習者: {level_text}"]
    if weaknesses:
        lines.append(f"この学習者が過去につまずいた点(関係があれば確かめる問題にする): {'、'.join(weaknesses)}")
    if known_topics:
        lines.append("記録済みの教科/単元(同じ内容ならこの名前を使う): "
                     + "、".join(f"{s}/{u}" for s, u in known_topics[:20]))
    count = len(avoid) + variation
    if count:
        lines.append(f"この学習者にはすでに {len(avoid)} 問出しています。前とは題材・数値・文を変えた新しい問題にしてください。")
    lines.append(f"(任意)文章題にする場合の題材の例: {THEME_HINTS[count % len(THEME_HINTS)]}。"
                 "不自然になるなら使わず、単元の内容を優先する。")
    return [{"role": "system", "content": GENERATOR_PROMPT}, {"role": "user", "content": "\n".join(lines)}]


def check_text_answer(backend: LLMBackend, problem: Problem) -> bool | None:
    """文章で答える問題は解き直しで比べられないので、正解が答えとして妥当かを LLM に確かめさせる。"""
    try:
        data = backend.chat_json(
            [{"role": "system", "content": ANSWER_CHECK_PROMPT},
             {"role": "user", "content": f"問題: {problem.question}\n正解: {problem.answer}"}],
            ANSWER_CHECK_SCHEMA, temperature=0,
        )
    except LLMError:
        return None
    return data.get("valid") if isinstance(data.get("valid"), bool) else None


def resolve_text_answer(backend: LLMBackend, problem: Problem) -> bool | None:
    """文章の正解がチェックで不合格なら、問題を解かせて正解を作り直し、もう一度チェックする。
    作り直せたら problem.answer を書き換えて True を返す。"""
    try:
        data = backend.chat_json(
            [{"role": "system", "content": TEXT_SOLVER_PROMPT}, {"role": "user", "content": problem.question}],
            TEXT_SOLVER_SCHEMA, temperature=0,
        )
    except LLMError:
        return None
    answer = data.get("answer").strip() if isinstance(data.get("answer"), str) else ""
    if not answer:
        return False
    original = problem.answer
    problem.answer = answer
    ok = check_text_answer(backend, problem)
    if ok is not True:
        problem.answer = original
        return ok
    problem.explanation = ""  # 解説は元の(壊れた)正解をもとに書かれているので使わない
    problem.hints = [h for h in problem.hints if not problem.leak_check(h).leaked]
    problem.hints += GENERIC_HINTS[len(problem.hints):MAX_HINTS]
    return True


def is_similar_question(a: str, b: str) -> bool:
    """言い回しだけを変えた同じ問題かどうか。
    数値が同じで、一方の語句(漢字・カタカナ・英単語のまとまり)がもう一方にすべて含まれていれば同じとみなす。
    例: 「電子はどのように動いているか」と「電子が原子核の周りをどのように動いているか」→ 同じ
        「頂点とは何か」と「軸とは何か」、「go の過去形」と「see の過去形」→ 別"""
    if compact(a) == compact(b):
        return True
    if sorted(extract_numbers(a)) != sorted(extract_numbers(b)):
        return False
    ta = set(_TERM_RE.findall(base_normalize(a).lower()))
    tb = set(_TERM_RE.findall(base_normalize(b).lower()))
    return bool(ta and tb) and (ta <= tb or tb <= ta)


def verify_problem(backend: LLMBackend, problem: Problem, check_text: bool = False) -> bool | None:
    """数値問題は、正解を見せずに別の呼び出しで解き直し、一致するか確かめる。
    check_text が True なら、文章の問題も正解の妥当性を LLM に確かめさせる。"""
    if problem.answer_type != "numeric":
        if not check_text:
            return None
        ok = check_text_answer(backend, problem)
        return resolve_text_answer(backend, problem) if ok is False else ok
    values = _solve(backend, problem.question)
    if values is None:
        return None
    if _same_values(values, problem.numeric_values):
        return True
    # 解が複数ある問題で、作問側が一部の解しか書かなかった場合(例: 正解「3」、解き直し「2, 3」)。
    # もう一度解き直して同じ結果になれば、解き直しの答えを正解として採用する。
    if len(values) > len(problem.numeric_values) and _covers(values, problem.numeric_values):
        again = _solve(backend, problem.question)
        if again is not None and _same_values(again, values):
            problem.numeric_values = values
            problem.answer = ", ".join(_format_number(v) for v in values)
            return True
    return False


def _solve(backend: LLMBackend, question: str) -> list[float] | None:
    try:
        data = backend.chat_json(
            [{"role": "system", "content": SOLVER_PROMPT}, {"role": "user", "content": question}],
            SOLVER_SCHEMA, temperature=0,
        )
    except LLMError:
        return None
    return [float(v) for v in data.get("values") or [] if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _covers(values: list[float], expected: list[float]) -> bool:
    """expected の数値がすべて values に含まれるか(重複は1回ずつ数える)。"""
    remaining = list(values)
    for e in expected:
        match = next((v for v in remaining if same_number(v, e)), None)
        if match is None:
            return False
        remaining.remove(match)
    return True


def _same_values(values: list[float], expected: list[float]) -> bool:
    return len(values) == len(expected) and _covers(values, expected)


def _format_number(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def generate_problem(backend: LLMBackend, *, topic: str, difficulty: int = 1, level_text: str = "",
                     avoid: list[str] = (), known_topics: list[tuple[str, str]] = (),
                     weaknesses: list[str] = (), check_text: bool = False) -> Problem:
    """問題を作る。数値問題は解き直して検証し、食い違えば作り直す。作れなければ LLMError。"""
    def messages_for(variation: int) -> list[dict]:
        return build_generation_messages(topic=topic, difficulty=difficulty, level_text=level_text,
                                         avoid=list(avoid), known_topics=list(known_topics),
                                         weaknesses=list(weaknesses), variation=variation)

    last: Problem | None = None
    for attempt in range(MAX_GENERATION_TRIES):
        temperature = GENERATION_TEMPERATURES[min(attempt, len(GENERATION_TEMPERATURES) - 1)]
        try:
            problem = parse_problem(backend.chat_json(messages_for(attempt), PROBLEM_SCHEMA, temperature=temperature),
                                    topic=topic, difficulty=difficulty)
        except (LLMError, ValueError):
            continue
        if any(is_similar_question(problem.question, q) for q in avoid):
            continue  # 前に出した問題と同じ。指示を無視されることがあるのでプログラムで弾く
        problem.verified = verify_problem(backend, problem, check_text)
        if problem.verified is not False:
            return problem
        last = problem  # 解き直しと食い違った。作り直してみる
    if last is not None:
        return last  # 検証できなかった問題として使う(採点の重みを下げる)
    raise LLMError("問題を作れませんでした。もう一度試すか、学びたい内容を具体的に書いてください。")
