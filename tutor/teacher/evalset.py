"""評価用の問題と回答ケース(数学・物理・英語)。単体テストとベンチマークで共用する。

正解はすべて人が検算したもの。expected は人が判断した正しい判定。
rule が True のケースは、LLM なしでプログラムだけで判定できる(数値問題・「分からない」など)。
"""
from dataclasses import dataclass

from .problem import Problem


def _p(subject: str, unit: str, question: str, answer: str, *, numeric: tuple = (), key_points: tuple = (),
       hints: tuple, explanation: str, requires_explanation: bool = False) -> Problem:
    return Problem(subject=subject, unit=unit, topic=unit, question=question, answer=answer,
                   answer_type="numeric" if numeric else "text", numeric_values=[float(v) for v in numeric],
                   key_points=list(key_points), hints=list(hints), explanation=explanation,
                   requires_explanation=requires_explanation, difficulty=1,
                   verified=True if numeric else None)


PROBLEMS: dict[str, Problem] = {
    "quadratic": _p(
        "数学", "二次関数", "二次関数 y = x^2 - 4x + 3 のグラフの頂点の座標を求めなさい。", "(2, -1)",
        numeric=(2, -1), key_points=("平方完成して (x-p)^2+q の形にする",),
        hints=("平方完成を使います。", "x^2 - 4x を (x - □)^2 の形で表すことを考えましょう。",
               "(x - □)^2 を展開したときに出てくる定数を、元の式と比べて調整しましょう。"),
        explanation="y = (x-2)^2 - 1 と平方完成できるので、頂点は (2, -1)。"),
    "derivative": _p(
        "数学", "微分積分", "f(x) = x^3 - 3x のとき、f'(2) の値を求めなさい。", "9",
        numeric=(9,), key_points=("f'(x) = 3x^2 - 3",),
        hints=("まず f(x) を微分して f'(x) を求めます。", "x^n を微分すると n x^(n-1) になります。",
               "求めた f'(x) の x に 2 を代入しましょう。"),
        explanation="f'(x) = 3x^2 - 3 なので f'(2) = 12 - 3 = 9。"),
    "integral": _p(
        "数学", "微分積分", "定積分 ∫[0→2] 3x^2 dx の値を求めなさい。", "8",
        numeric=(8,), key_points=("原始関数は x^3",),
        hints=("3x^2 の原始関数(微分すると 3x^2 になる関数)を考えます。",
               "原始関数に上端の値と下端の値を代入します。", "上端を代入した値から、下端を代入した値を引きます。"),
        explanation="原始関数は x^3 なので、2^3 - 0^3 = 8。"),
    "circuit": _p(
        "物理", "電気回路", "4Ω と 6Ω の抵抗を直列につなぎ、20V の電源につないだ。回路に流れる電流は何 A か。", "2 A",
        numeric=(2,), key_points=("直列の合成抵抗は和(10Ω)", "オームの法則 I = V / R"),
        hints=("直列につないだ抵抗は、まとめて1つの抵抗と考えられます。", "直列の合成抵抗は、それぞれの抵抗の和です。",
               "オームの法則 V = RI を、電流 I について解きましょう。"),
        explanation="合成抵抗は 4 + 6 = 10Ω。I = V / R = 20 / 10 = 2 A。"),
    "bohr_ratio": _p(
        "物理", "ボーアの原子模型", "ボーアの原子模型で、水素原子の電子が n = 3 の軌道にあるとき、"
        "軌道半径は n = 1 のときの何倍か。", "9倍",
        numeric=(9,), key_points=("軌道半径は n^2 に比例する",),
        hints=("ボーアの原子模型では、軌道半径は量子数 n によって決まります。", "軌道半径は n の何乗に比例するかを思い出しましょう。",
               "n = 1 と n = 3 で、その量を比べましょう。"),
        explanation="軌道半径は n^2 に比例するので、3^2 / 1^2 = 9 倍。"),
    "bohr_explain": _p(
        "物理", "ボーアの原子模型", "ボーアの原子模型にもとづいて、水素原子が特定の波長の光だけを放出する理由を説明しなさい。",
        "電子はとびとびのエネルギーをもつ軌道にしか存在できず、エネルギーの高い軌道から低い軌道へ移るときに、"
        "そのエネルギー差に相当する光を放出するから。",
        key_points=("電子のエネルギーはとびとび(量子化されている)", "軌道間を移るときにエネルギー差の光を放出する"),
        hints=("ボーアの原子模型で、電子がいられる軌道に制限があったかを思い出しましょう。",
               "電子が別の軌道に移るとき、エネルギーはどうなるかを考えましょう。",
               "放出される光のエネルギーと、2つの軌道のエネルギーの関係を考えましょう。"),
        explanation="電子のエネルギーは量子化されており、軌道間の遷移で差のエネルギー hν の光を出すため、"
                    "放出される光の波長はとびとびになる。",
        requires_explanation=True),
    "grammar": _p(
        "英語", "文法", "次の文の( )に入る正しい形を1語で答えなさい: She ( ) to school yesterday. (go)", "went",
        key_points=("yesterday があるので過去形", "go の過去形は不規則変化"),
        hints=("文の中に、時を表す語がないか探しましょう。", "yesterday は過去を表すので、動詞は過去形にします。",
               "go は規則変化(-ed)ではなく、不規則に変化する動詞です。"),
        explanation="yesterday があるので過去形。go の過去形は went。"),
    "reading": _p(
        "英語", "英文解釈", "次の英文を日本語に訳しなさい: I have lived in Tokyo for five years.", "私は5年間東京に住んでいる。",
        key_points=("現在完了の継続(今もずっと住んでいる)", "for five years = 5年間"),
        hints=("have + 過去分詞 の形が何を表すかを考えましょう。", "for + 期間 は「〜の間」という意味です。",
               "今も続いている状態として訳しましょう。"),
        explanation="現在完了の継続用法。「(ずっと)5年間東京に住んでいる」と訳す。"),
}


@dataclass(frozen=True)
class AnswerCase:
    problem: str   # PROBLEMS のキー
    kind: str      # correct / incorrect / partial / dont_know / off_topic / unclear
    answer: str
    expected: str  # 人が判断した正しい判定
    rule: bool     # LLM なしで判定できるか


CASES: list[AnswerCase] = [
    # 数学: 二次関数
    AnswerCase("quadratic", "correct", "(2, -1)", "correct", True),
    AnswerCase("quadratic", "correct", "頂点は x=2, y=-1 です", "correct", True),
    AnswerCase("quadratic", "incorrect", "(-2, 1)", "incorrect", True),
    AnswerCase("quadratic", "partial", "(2, 1)", "partial", True),
    AnswerCase("quadratic", "dont_know", "わかりません", "dont_know", True),
    AnswerCase("quadratic", "off_topic", "今日はいい天気ですね", "off_topic", False),
    AnswerCase("quadratic", "unclear", "x---!!!!!!", "unclear", False),
    # 数学: 微分積分
    AnswerCase("derivative", "correct", "f'(x)=3x^2-3 なので f'(2)=12-3=9", "correct", True),
    AnswerCase("derivative", "incorrect", "12", "incorrect", True),
    AnswerCase("derivative", "partial", "9 か 12", "partial", True),
    AnswerCase("integral", "correct", "8", "correct", True),
    AnswerCase("integral", "incorrect", "12", "incorrect", True),
    AnswerCase("integral", "dont_know", "分からない", "dont_know", True),
    # 物理: 電気回路
    AnswerCase("circuit", "correct", "合成抵抗は10Ωなので 2A", "correct", True),
    AnswerCase("circuit", "incorrect", "0.5 A", "incorrect", True),
    AnswerCase("circuit", "off_topic", "電池が好きです", "off_topic", False),
    # 物理: ボーアの原子模型
    AnswerCase("bohr_ratio", "correct", "九倍", "correct", True),
    AnswerCase("bohr_ratio", "incorrect", "3倍", "incorrect", True),
    AnswerCase("bohr_explain", "correct", "電子のエネルギーはとびとびの値しかとれず、高い軌道から低い軌道へ移るときに"
               "そのエネルギー差の分の光を出すから", "correct", False),
    AnswerCase("bohr_explain", "partial", "電子が軌道を移るときに光が出るから", "partial", False),
    AnswerCase("bohr_explain", "incorrect", "原子核が光っているから", "incorrect", False),
    AnswerCase("bohr_explain", "dont_know", "さっぱりわからない", "dont_know", True),
    # 英語: 文法
    AnswerCase("grammar", "correct", "went", "correct", False),
    AnswerCase("grammar", "incorrect", "goed", "incorrect", False),
    AnswerCase("grammar", "off_topic", "I like soccer", "off_topic", False),
    # 英語: 英文解釈
    AnswerCase("reading", "correct", "私は東京に5年間住んでいます", "correct", False),
    AnswerCase("reading", "partial", "私は東京に住んでいる", "partial", False),
    AnswerCase("reading", "incorrect", "私は5年前に東京に住んだ", "incorrect", False),
    AnswerCase("reading", "dont_know", "わからない", "dont_know", True),
]
