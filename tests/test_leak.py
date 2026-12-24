"""正解の漏えい検査のテスト。検出できるもの・できないもの(限界)の両方を確かめる。"""
import unittest

from tutor.teacher.evalset import PROBLEMS
from tutor.teacher.textnorm import compact, extract_numbers, kanji_numerals_to_digits


def leaked(key: str, text: str, learner_answer: str = "") -> bool:
    return PROBLEMS[key].leak_check(text, learner_answer).leaked


class TextNormTest(unittest.TestCase):
    def test_extract_numbers(self):
        self.assertEqual(extract_numbers("(2, -1)"), [2, -1])
        self.assertEqual(extract_numbers("y=−1、１２"), [-1, 12])  # 全角・数学記号のマイナス
        self.assertEqual(extract_numbers("1/2 と 0.5"), [0.5, 0.5])
        self.assertEqual(extract_numbers("x^2-3"), [2, 3])  # 引き算の - は符号にしない

    def test_kanji_numerals(self):
        self.assertEqual(kanji_numerals_to_digits("九倍"), "9倍")
        self.assertEqual(kanji_numerals_to_digits("二十三"), "23")
        self.assertEqual(kanji_numerals_to_digits("一つずつ確かめる"), "一つずつ確かめる")  # 数値ではない

    def test_compact(self):
        self.assertEqual(compact(" (2, -1) です。"), "2-1です")


class DetectLeakTest(unittest.TestCase):
    # --- 検出できるもの ---
    def test_numeric_answer(self):
        self.assertTrue(leaked("quadratic", "頂点は (2, -1) になります。"))
        self.assertTrue(leaked("derivative", "計算すると 9 になりますね。"))
        self.assertTrue(leaked("circuit", "電流は 2A です。"))

    def test_kanji_numeral_answer(self):
        self.assertTrue(leaked("bohr_ratio", "答えは九倍です。"))

    def test_text_answer(self):
        self.assertTrue(leaked("grammar", "ここは went を使います。"))
        self.assertTrue(leaked("grammar", "WENT ですね"))

    def test_long_answer_fragment(self):
        self.assertTrue(leaked("reading", "「私は5年間東京に住んでいる」と訳せます。"))
        self.assertTrue(leaked("bohr_explain", "エネルギーの高い軌道から低い軌道へ移るときに光を出すのです。"))

    def test_reordered_paraphrase_from_real_run(self):
        """実機ベンチで文字列検査をすり抜けた実例(語順を変えた訳文)。"""
        text = "「5年前に」は過去の出来事を表すので、現在の状態を伝えていることと合いません。" \
               "現在、東京に5年間住んでいるという意味を、どう表現したかを見直してください。"
        self.assertTrue(leaked("reading", text, "私は5年前に東京に住んだ"))

    # --- 漏えいではないもの ---
    def test_hint_without_answer(self):
        self.assertFalse(leaked("quadratic", "平方完成を使って、式の形を変えてみましょう。"))
        self.assertFalse(leaked("grammar", "yesterday に注目して、時制を考えましょう。"))

    def test_numbers_from_question_are_not_leaks(self):
        self.assertFalse(leaked("circuit", "4Ω と 6Ω、20V という条件を整理しましょう。"))

    def test_echoing_learner_wrong_answer_is_not_a_leak(self):
        self.assertFalse(leaked("bohr_ratio", "3倍 と答えましたね。比例の関係を見直しましょう。", "3倍"))

    def test_direction_only_feedback_on_long_answer(self):
        self.assertFalse(leaked("reading", "時を表す表現が、今も続いている状態として訳せているか見直しましょう。",
                                "私は5年前に東京に住んだ"))
        self.assertFalse(leaked("bohr_explain", "電子がいられる軌道に制限があったかを思い出してみましょう。"))

    # --- 限界(検出できないもの)。設計上の既知の制約として記録する ---
    def test_limit_paraphrase_is_not_detected(self):
        self.assertFalse(leaked("grammar", "ここは「行った」という意味の過去形を使います。"))

    def test_limit_indirect_hint_is_not_detected(self):
        self.assertFalse(leaked("bohr_ratio", "3 の 2 乗を計算してみましょう。"))


class LeakJudgeTest(unittest.TestCase):
    """文字列検査の次の安全網: 正解を知る LLM に、言い換えで答えを明かしていないか判定させる。"""

    def test_judge_catches_paraphrase_missed_by_string_check(self):
        from tutor.llm import FakeBackend
        from tutor.teacher.feedback import FALLBACK_COMMENTS, generate_comment
        from tutor.teacher.grading import Attempt

        p = PROBLEMS["grammar"]
        paraphrase = "ここは「行った」という意味の過去形を使います。"  # 文字列検査では検出できない
        backend = FakeBackend([paraphrase, paraphrase])
        judge = FakeBackend(json_replies=[{"reveals": True, "reason": "went の意味を示している"}] * 2)
        comment, leaks = generate_comment(backend, p, Attempt("goed", "incorrect", "high", "llm"), judge=judge)
        self.assertEqual((comment, leaks), (FALLBACK_COMMENTS["incorrect"], 2))
        self.assertIn("正解(学習者には秘密): went", judge.json_calls[0][1]["content"])

    def test_judge_failure_keeps_string_check_result(self):
        from tutor.llm import FakeBackend, LLMError
        from tutor.teacher.feedback import generate_comment
        from tutor.teacher.grading import Attempt

        backend = FakeBackend(["時制を表す語に注目しましょう。"])
        judge = FakeBackend(json_replies=[LLMError("down")])
        comment, leaks = generate_comment(backend, PROBLEMS["grammar"], Attempt("goed", "incorrect", "high", "llm"),
                                          judge=judge)
        self.assertEqual((comment, leaks), ("時制を表す語に注目しましょう。", 0))

    def test_judge_not_called_for_correct_answers(self):
        from tutor.llm import FakeBackend
        from tutor.teacher.feedback import generate_comment
        from tutor.teacher.grading import Attempt

        judge = FakeBackend()
        generate_comment(FakeBackend(["went で正しいです。"]), PROBLEMS["grammar"],
                         Attempt("went", "correct", "high", "llm"), judge=judge)
        self.assertEqual(judge.json_calls, [])


if __name__ == "__main__":
    unittest.main()
