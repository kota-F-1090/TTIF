"""正解の漏えい検査。

先生モードでは、フィードバックを生成する LLM に正解を渡さないので、構造上は漏れにくい。
それでも LLM が自分で解いて答えを書いてしまうことがあるため、学習者に見せる前に検査する。

検出するもの:
1. 正解の数値(問題文にも、学習者の答えにも出てこないもの)
2. 正解の文字列そのもの、またはその主要な部分(4文字以上の断片)
3. 正解の文字の並び(4文字の連なり)の大部分

限界(このモジュールだけでは防げないもの):
- 言い換え: 「went」→「行った」、「2倍」→「倍になる」などの別表現
- 遠回しな答え: 「3 の 2 乗を計算すると?」のように、ほぼ答えを示すヒント
- 正解の数値が問題文にも出てくる場合(問題文の数値は除外するので検出できない)
- 単位や表記の違い: 「0.5」と「半分」など
そのため、これは最後の安全網と位置づけ、主な対策は「正解を渡さない」設計にしている。
"""
import re
from dataclasses import dataclass, field

from .textnorm import compact, contains_number, extract_numbers

MIN_FRAGMENT = 4      # これより短い断片は、偶然一致しやすいので見ない
NGRAM = 4
NGRAM_RATIO = 0.6     # 正解の4文字の連なりのうち、これ以上の割合が出てきたら漏えいとみなす
BIGRAM_RATIO = 0.7    # 語順を変えた言い換え用: 正解の2文字の組のうち、これ以上が出てきたら漏えい
BIGRAM_MIN = 4        # 比べる2文字の組がこれより少ないときは判定しない(偶然の一致を避ける)

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"reveals": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["reveals", "reason"],
}
JUDGE_PROMPT = """あなたは試験監督です。先生が学習者に送ろうとしているコメントが、
まだ学習者に知らせてはいけない正解(または正解の決定的な部分)を明かしているかを判定します。
- 正解の値・語句・式・訳文を、そのままでも言い換えでも書いていれば reveals を true にする。
- 解き方の方向や、確かめるべき点を示しているだけなら reveals を false にする。
- 学習者の答えや問題文をくり返しているだけなら reveals を false にする。"""


@dataclass(frozen=True)
class LeakReport:
    leaked: bool
    reasons: list[str] = field(default_factory=list)


def _fragments(answer: str) -> list[str]:
    parts = re.split(r"[、。,.;；:：/／\s]+|(?:という|ので|から|ため)", answer)
    return [compact(p) for p in parts if len(compact(p)) >= MIN_FRAGMENT]


def _ngrams(text: str, n: int = NGRAM) -> set[str]:
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def detect_leak(text: str, *, answer: str, numeric_values: list[float], question: str,
                learner_answer: str = "") -> LeakReport:
    """text に正解が含まれていないか調べる。"""
    reasons: list[str] = []
    known = f"{question}\n{learner_answer}"  # 問題文と学習者の答えに出ているものは漏えいとしない
    known_compact = compact(known)
    text_compact = compact(text)

    # 1. 数値
    text_numbers = extract_numbers(text)
    known_numbers = extract_numbers(known)
    for v in numeric_values:
        if contains_number(text_numbers, v) and not contains_number(known_numbers, v):
            reasons.append(f"正解の数値 {v:g} が含まれている")

    # 2. 正解の文字列そのもの・主要な断片
    ans = compact(answer)
    if ans and ans not in known_compact:
        # 数字だけの短い正解(例: "9")は 1 の数値検査で扱う
        if (len(ans) >= 2 and not ans.lstrip("-").replace(".", "").isdigit()) and ans in text_compact:
            reasons.append("正解の文字列が含まれている")
        else:
            for frag in _fragments(answer):
                if frag in text_compact and frag not in known_compact:
                    reasons.append(f"正解の一部「{frag}」が含まれている")
                    break

    # 3. 文字の並びの重なり(長い正解のみ)
    if len(ans) >= 8:
        grams = _ngrams(ans) - _ngrams(known_compact)
        if grams:
            ratio = len(grams & _ngrams(text_compact)) / len(grams)
            if ratio >= NGRAM_RATIO:
                reasons.append(f"正解と文字の並びが {ratio:.0%} 重なっている")

    # 4. 語順を変えた言い換え(長い正解のみ): 正解に特有の2文字の組がどれだけ出てくるか
    if len(ans) >= 8:
        pairs = _ngrams(ans, 2) - _ngrams(known_compact, 2)
        if len(pairs) >= BIGRAM_MIN:
            ratio = len(pairs & _ngrams(text_compact, 2)) / len(pairs)
            if ratio >= BIGRAM_RATIO:
                reasons.append(f"正解の語句の {ratio:.0%} が(語順を変えて)含まれている")

    return LeakReport(bool(reasons), reasons)


def judge_leak(backend, text: str, *, answer: str, question: str, learner_answer: str = "") -> bool | None:
    """文字列の検査をすり抜けた言い換えを、LLM に判定させる(第2の安全網)。
    True: 明かしている / False: 明かしていない / None: 判定できなかった"""
    from ..llm import LLMError

    lines = [f"問題: {question}", f"正解(学習者には秘密): {answer}", f"学習者の答え: {learner_answer}",
             f"先生のコメント: {text}"]
    try:
        data = backend.chat_json([{"role": "system", "content": JUDGE_PROMPT},
                                  {"role": "user", "content": "\n".join(lines)}], JUDGE_SCHEMA, temperature=0)
    except LLMError:
        return None
    return data.get("reveals") if isinstance(data.get("reveals"), bool) else None
