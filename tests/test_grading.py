"""採点(grading)と問題の検証(problem)のテスト。LLM は FakeBackend で置き換える。"""
import copy
import unittest

from tutor.llm import FakeBackend, LLMError
from tutor.teacher.evalset import CASES, PROBLEMS
from tutor.teacher.grading import grade_answer, is_dont_know, rule_numeric_verdict
from tutor.teacher.problem import GENERIC_HINTS, parse_problem, verify_problem


def problem(key: str):
    return copy.deepcopy(PROBLEMS[key])


def llm(verdict: str, confidence: str = "high", misconception: str = "", quality: int = -1) -> dict:
    return {"verdict": verdict, "confidence": confidence, "misconception": misconception,
            "explanation_quality": quality}


class RuleTest(unittest.TestCase):
    def test_all_rule_decidable_cases(self):
        """6単元の評価ケースのうち、プログラムだけで判定できるものが正しく判定されること。"""
        for case in [c for c in CASES if c.rule]:
            with self.subTest(problem=case.problem, answer=case.answer):
                if case.expected == "dont_know":
                    self.assertTrue(is_dont_know(case.answer))
                else:
                    self.assertEqual(rule_numeric_verdict(PROBLEMS[case.problem], case.answer), case.expected)

    def test_dont_know_variants(self):
        for text in ["わからない", "分かりません", "さっぱりわからない", "知りません", "I don't know", "パス"]:
            with self.subTest(text=text):
                self.assertTrue(is_dont_know(text))
        for text in ["分からないけど 9 かな", "わかった!答えは went です"]:
            with self.subTest(text=text):
                self.assertFalse(is_dont_know(text))

    def test_text_problem_has_no_rule(self):
        self.assertIsNone(rule_numeric_verdict(PROBLEMS["grammar"], "went"))
        self.assertIsNone(rule_numeric_verdict(PROBLEMS["quadratic"], "平方完成します"))


class GradeAnswerTest(unittest.TestCase):
    def test_correct_numeric_needs_no_llm(self):
        backend = FakeBackend()
        a = grade_answer(backend, problem("derivative"), "9")
        self.assertEqual((a.verdict, a.confidence, a.graded_by), ("correct", "high", "rule"))
        self.assertEqual(backend.json_calls, [])

    def test_wrong_numeric_uses_llm_only_for_misconception(self):
        backend = FakeBackend(json_replies=[llm("incorrect", misconception="微分の公式の係数を落としている")])
        a = grade_answer(backend, problem("derivative"), "12")
        self.assertEqual((a.verdict, a.confidence, a.graded_by), ("incorrect", "high", "rule+llm"))
        self.assertEqual(a.misconception, "微分の公式の係数を落としている")

    def test_rule_wins_but_disagreement_lowers_confidence(self):
        backend = FakeBackend(json_replies=[llm("correct")])  # LLM は誤って正解と判定
        a = grade_answer(backend, problem("derivative"), "12")
        self.assertEqual((a.verdict, a.confidence), ("incorrect", "medium"))

    def test_llm_only_grade_is_capped_at_medium(self):
        """AI だけの採点はそのまま確定させない(自信を最大 medium にする)。"""
        backend = FakeBackend(json_replies=[llm("correct", "high")])
        a = grade_answer(backend, problem("grammar"), "went")
        self.assertEqual((a.verdict, a.confidence, a.graded_by), ("correct", "medium", "llm"))

    def test_unverified_problem_gives_low_confidence(self):
        p = problem("derivative")
        p.verified = False
        a = grade_answer(FakeBackend(), p, "9")
        self.assertEqual(a.confidence, "low")

    def test_misconception_containing_answer_is_dropped(self):
        backend = FakeBackend(json_replies=[llm("incorrect", misconception="go の過去形は went なのに goed とした")])
        a = grade_answer(backend, problem("grammar"), "goed")
        self.assertEqual(a.misconception, "")

    def test_grader_failure_is_ungraded(self):
        backend = FakeBackend(json_replies=[LLMError("down"), {"verdict": "???"}])
        a = grade_answer(backend, problem("grammar"), "went")
        self.assertEqual(a.verdict, "ungraded")
        self.assertFalse(a.counted)

    def test_grader_failure_falls_back_to_rule(self):
        backend = FakeBackend(json_replies=[LLMError("down"), LLMError("down")])
        a = grade_answer(backend, problem("circuit"), "0.5 A")
        self.assertEqual((a.verdict, a.graded_by), ("incorrect", "rule"))

    def test_symbols_only_is_unclear_and_dont_know_is_rule(self):
        backend = FakeBackend()
        self.assertEqual(grade_answer(backend, problem("quadratic"), "!!!---").verdict, "unclear")
        self.assertEqual(grade_answer(backend, problem("quadratic"), "わかりません").verdict, "dont_know")
        self.assertEqual(backend.json_calls, [])

    def test_explanation_quality_only_for_explanation_problems(self):
        backend = FakeBackend(json_replies=[llm("partial", quality=1), llm("correct", quality=2)])
        a = grade_answer(backend, problem("bohr_explain"), "電子が軌道を移るときに光が出るから")
        self.assertEqual(a.explanation_quality, 1)
        b = grade_answer(backend, problem("grammar"), "went")
        self.assertIsNone(b.explanation_quality)

    def test_grader_prompt_contains_answer_but_is_separate(self):
        backend = FakeBackend(json_replies=[llm("correct")])
        grade_answer(backend, problem("grammar"), "went")
        self.assertIn("正解: went", backend.json_calls[0][1]["content"])  # 採点側だけが正解を知る


class ProblemTest(unittest.TestCase):
    def generated(self, **overrides) -> dict:
        data = {"subject": "数学", "unit": "微分積分", "question": "f(x)=x^2 のとき f'(3) は?", "answer": "6",
                "answer_type": "numeric", "numeric_values": [6], "key_points": ["f'(x)=2x"],
                "hints": ["微分しましょう", "答えは 6 です", "x に 3 を代入"], "explanation": "2×3=6",
                "requires_explanation": False}
        data.update(overrides)
        return data

    def test_hint_containing_answer_is_removed(self):
        p = parse_problem(self.generated(), topic="微分", difficulty=1)
        self.assertEqual(p.hints, ["微分しましょう", "x に 3 を代入", GENERIC_HINTS[2]])

    def test_numeric_values_follow_displayed_answer(self):
        p = parse_problem(self.generated(numeric_values=[7]), topic="微分", difficulty=1)
        self.assertEqual(p.numeric_values, [6.0])

    def test_numeric_without_numbers_becomes_text(self):
        p = parse_problem(self.generated(answer="傾き", numeric_values=[]), topic="微分", difficulty=1)
        self.assertEqual(p.answer_type, "text")

    def test_missing_fields_are_rejected(self):
        for key in ("question", "answer", "subject"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_problem(self.generated(**{key: ""}), topic="t", difficulty=1)

    def test_verify(self):
        p = problem("quadratic")
        self.assertTrue(verify_problem(FakeBackend(json_replies=[{"values": [-1, 2]}]), p))  # 順不同
        self.assertFalse(verify_problem(FakeBackend(json_replies=[{"values": [2, 1]}]), p))
        self.assertIsNone(verify_problem(FakeBackend(json_replies=[LLMError("x")]), p))
        self.assertIsNone(verify_problem(FakeBackend(), problem("grammar")))  # 既定では文章問題は検証しない

    def test_verify_repairs_partial_answer(self):
        """作問側が解の一部しか書かなかった場合(実機で出た「3」のみ)、2回の解き直しが一致すれば補う。"""
        p = problem("quadratic")
        p.answer, p.numeric_values = "2", [2.0]
        backend = FakeBackend(json_replies=[{"values": [2, -1]}, {"values": [-1, 2]}])
        self.assertTrue(verify_problem(backend, p))
        self.assertEqual(sorted(p.numeric_values), [-1.0, 2.0])
        self.assertEqual(p.answer, "2, -1")

    def test_verify_does_not_repair_when_resolves_disagree(self):
        p = problem("quadratic")
        p.answer, p.numeric_values = "2", [2.0]
        self.assertFalse(verify_problem(FakeBackend(json_replies=[{"values": [2, -1]}, {"values": [2, 5]}]), p))
        self.assertEqual(p.numeric_values, [2.0])  # 正解は書き換えない
        # 解き直しが作問側の値を含まない(食い違う)ときは、2回目を呼ばずに不一致とする
        self.assertFalse(verify_problem(FakeBackend(json_replies=[{"values": [3, 4]}]), p))

    def test_check_text_answer(self):
        bad = problem("reading")
        bad.answer = "the meaning of the sentence is expressed in Japanese"  # 実機で出た壊れた正解
        self.assertFalse(verify_problem(FakeBackend(json_replies=[{"valid": False, "reason": "訳文ではない"}]),
                                        bad, check_text=True))
        self.assertTrue(verify_problem(FakeBackend(json_replies=[{"valid": True, "reason": ""}]),
                                       problem("reading"), check_text=True))
        self.assertIsNone(verify_problem(FakeBackend(json_replies=[LLMError("x")]), problem("reading"),
                                         check_text=True))

    def test_broken_text_answer_is_resolved(self):
        """チェックで不合格の正解は、問題を解かせて作り直す(実機で出た「日本語に訳す」という正解の例)。"""
        p = problem("reading")
        p.answer = "日本語に訳す"
        backend = FakeBackend(json_replies=[{"valid": False, "reason": "訳文ではない"},
                                            {"answer": "私は5年間東京に住んでいる。"},
                                            {"valid": True, "reason": ""}])
        self.assertTrue(verify_problem(backend, p, check_text=True))
        self.assertEqual(p.answer, "私は5年間東京に住んでいる。")
        self.assertEqual(p.explanation, "")

    def test_unresolvable_text_answer_keeps_original(self):
        p = problem("reading")
        p.answer = "日本語に訳す"
        backend = FakeBackend(json_replies=[{"valid": False, "reason": ""}, {"answer": "訳す"},
                                            {"valid": False, "reason": ""}])
        self.assertFalse(verify_problem(backend, p, check_text=True))
        self.assertEqual(p.answer, "日本語に訳す")

    def test_previous_questions_are_not_copied_into_prompt(self):
        """小さなモデルは指示に入れた過去の問題文を写すため、問題文そのものは渡さない(実機で確認した不具合)。"""
        from tutor.teacher.problem import build_generation_messages
        msgs = build_generation_messages(topic="英文解釈", difficulty=1, level_text="", known_topics=[],
                                         weaknesses=[], avoid=["The cat sat on the windowsill."])
        sent = "\n".join(m["content"] for m in msgs)
        self.assertNotIn("windowsill", sent)
        self.assertIn("すでに 1 問出しています", sent)

    def test_similar_question(self):
        from tutor.teacher.problem import is_similar_question
        self.assertTrue(is_similar_question("ボーアの原子模型では、電子はどのように動いているか？",
                                            "ボーアの原子模型において、電子が原子核の周りをどのように動いているか？"))
        self.assertFalse(is_similar_question("二次関数 y = 2x² - 8x + 6 のグラフの頂点のx座標はいくつか？",
                                             "二次関数 y = -3x² + 18x - 10 のグラフの頂点のx座標はいくつか？"))
        self.assertFalse(is_similar_question("go の過去形を答えなさい", "英文を日本語に訳しなさい: I am happy."))
        self.assertFalse(is_similar_question("go の過去形を答えなさい", "see の過去形を答えなさい"))
        self.assertFalse(is_similar_question("二次関数の頂点とは何か", "二次関数の軸とは何か"))


if __name__ == "__main__":
    unittest.main()
