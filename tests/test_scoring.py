"""採点ロジック v2 のテスト。同じ記録から必ず同じ点数になることを確かめる。"""
import unittest

from tutor.teacher.grading import Attempt
from tutor.teacher.scoring import ProblemScore, next_difficulty, score_problem, unit_mastery


def a(verdict: str, confidence: str = "high", quality=None, disputed=False) -> Attempt:
    return Attempt("ans", verdict, confidence, "rule", explanation_quality=quality, disputed=disputed)


def score(attempts, hints=0, revealed=False, explain=False):
    return score_problem(attempts, hints_used=hints, revealed=revealed, requires_explanation=explain)


class ScoreProblemTest(unittest.TestCase):
    def test_first_try_correct(self):
        self.assertEqual(score([a("correct")]), ProblemScore(100.0, 1.0))

    def test_partial(self):
        self.assertEqual(score([a("partial")]).score, 50.0)

    def test_retry_and_hint_penalties(self):
        # 1回目不正解 → ヒント1つ → 2回目正解: 100 × 0.85 × 0.85
        self.assertEqual(score([a("incorrect"), a("correct")], hints=1).score, 72.2)
        self.assertEqual(score([a("correct")], hints=3).score, 55.0)

    def test_explanation_quality(self):
        self.assertEqual(score([a("correct", quality=1)], explain=True).score, 85.0)
        self.assertEqual(score([a("correct", quality=1)], explain=False).score, 100.0)

    def test_revealed_is_zero(self):
        self.assertEqual(score([a("partial")], revealed=True).score, 0.0)
        self.assertEqual(score([], revealed=True), ProblemScore(0.0, 1.0))

    def test_disputed_and_ungraded_are_not_counted(self):
        self.assertIsNone(score([a("correct", disputed=True)]))
        self.assertIsNone(score([a("ungraded")]))
        self.assertEqual(score([a("correct", disputed=True), a("incorrect")]).score, 0.0)

    def test_confidence_becomes_weight(self):
        self.assertEqual(score([a("correct", "medium")]).weight, 0.75)
        self.assertEqual(score([a("correct", "low")]).weight, 0.4)

    def test_deterministic(self):
        attempts = [a("incorrect"), a("partial", "medium"), a("correct", "low")]
        self.assertEqual({score(attempts, hints=2) for _ in range(5)}, {score(attempts, hints=2)})


class UnitMasteryTest(unittest.TestCase):
    def test_recent_results_weigh_more(self):
        improving = unit_mastery("数学", "二次関数", [ProblemScore(0, 1), ProblemScore(100, 1)])
        declining = unit_mastery("数学", "二次関数", [ProblemScore(100, 1), ProblemScore(0, 1)])
        self.assertGreater(improving.score, 50)
        self.assertLess(declining.score, 50)
        self.assertEqual(improving.score, 55.6)  # (1×100 + 0.8×0) / 1.8

    def test_low_confidence_counts_less(self):
        m = unit_mastery("s", "u", [ProblemScore(100, 1.0), ProblemScore(0, 0.4)])
        self.assertGreater(m.score, 50)

    def test_provisional(self):
        self.assertTrue(unit_mastery("s", "u", [ProblemScore(100, 1)] * 2).provisional)
        self.assertFalse(unit_mastery("s", "u", [ProblemScore(100, 1)] * 3).provisional)
        self.assertTrue(unit_mastery("s", "u", [ProblemScore(100, 0.4)] * 4).provisional)  # 信頼度が低い

    def test_empty(self):
        self.assertIsNone(unit_mastery("s", "u", []))


class DifficultyTest(unittest.TestCase):
    def test_adapts_to_last_result(self):
        self.assertEqual(next_difficulty(None, ProblemScore(100, 1), 1), 2)
        self.assertEqual(next_difficulty(None, ProblemScore(100, 1), 3), 3)
        self.assertEqual(next_difficulty(None, ProblemScore(0, 1), 2), 1)
        self.assertEqual(next_difficulty(None, ProblemScore(60, 1), 2), 2)

    def test_uses_mastery_when_no_last_result(self):
        m = unit_mastery("s", "u", [ProblemScore(90, 1)] * 3)
        self.assertEqual(next_difficulty(m, None, 1), 3)
        self.assertEqual(next_difficulty(None, None, 2), 1)


if __name__ == "__main__":
    unittest.main()
