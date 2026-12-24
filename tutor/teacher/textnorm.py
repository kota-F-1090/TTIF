"""文字列の正規化と数値の取り出し。採点と漏えい検査で共通に使う。"""
import re
import unicodedata

_KANJI_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_NUM_RE = re.compile(r"[〇零一二三四五六七八九十]+")
# 「一つ」「一度」「一緒」など、数値ではない漢字は変換しない
_KANJI_NON_NUMERIC_AFTER = set("つ度緒番般方部時旦生人回応切緒様")

_NUM_RE = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)(?:\s*/\s*(\d+(?:\.\d+)?))?(?![\d.])")
_PUNCT_RE = re.compile(r"[\s「」『』()（）\[\]{}、。,.!?！？:：;；'\"`$\\*_~]+")


def _kanji_to_int(s: str) -> int | None:
    """「九」「十二」「二十」「九十九」程度(0〜99)を整数にする。それ以外は None。"""
    if all(c in _KANJI_DIGITS for c in s):
        return int("".join(str(_KANJI_DIGITS[c]) for c in s))
    if s.count("十") == 1:
        tens_s, _, ones_s = s.partition("十")
        tens = 1 if tens_s == "" else _KANJI_DIGITS.get(tens_s) if len(tens_s) == 1 else None
        ones = 0 if ones_s == "" else _KANJI_DIGITS.get(ones_s) if len(ones_s) == 1 else None
        if tens is not None and ones is not None:
            return tens * 10 + ones
    return None


def kanji_numerals_to_digits(text: str) -> str:
    def repl(m: re.Match) -> str:
        after = text[m.end() : m.end() + 1]
        if after in _KANJI_NON_NUMERIC_AFTER:
            return m.group(0)
        value = _kanji_to_int(m.group(0))
        return m.group(0) if value is None else str(value)

    return _KANJI_NUM_RE.sub(repl, text)


def base_normalize(text: str) -> str:
    """全角→半角、マイナス記号の統一、漢数字→数字。空白や記号は残す。"""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("−", "-").replace("‐", "-").replace("–", "-")
    text = text.replace("×", "*").replace("÷", "/")
    return kanji_numerals_to_digits(text)


def compact(text: str) -> str:
    """比較用: 正規化して小文字にし、空白と記号を取り除く。"""
    return _PUNCT_RE.sub("", base_normalize(text).lower())


def extract_numbers(text: str) -> list[float]:
    """文中の数値を順に取り出す(分数 a/b は値に直す)。"""
    values = []
    for m in _NUM_RE.finditer(base_normalize(text)):
        num = float(m.group(1))
        if m.group(2) is not None:
            den = float(m.group(2))
            if den == 0:
                continue
            num /= den
        values.append(num)
    return values


def same_number(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-9, 1e-3 * max(abs(a), abs(b)))


def contains_number(values: list[float], target: float) -> bool:
    return any(same_number(v, target) for v in values)
