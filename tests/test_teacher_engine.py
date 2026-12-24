"""先生モード(TeacherEngine)の流れのテスト。

問題 → 回答 → 採点 → フィードバック → ヒント → 再回答 → 次の問題、を FakeBackend で再現する。
特に「AI が正解を先に言ってしまう」ケースで、学習者に正解が届かないことを確かめる。
"""
import unittest

from tutor.llm import FakeBackend, LLMError
from tutor.store import Repository, connect
from tutor.teacher.engine import TeacherEngine
from tutor.teacher.evalset import PROBLEMS
from tutor.teacher.feedback import FALLBACK_COMMENTS, build_feedback_messages
from tutor.teacher.grading import Attempt


def gen(key: str) -> dict:
    """evalset の問題を、問題生成 LLM の出力(JSON)の形にする。"""
    p = PROBLEMS[key]
    return {"subject": p.subject, "unit": p.unit, "question": p.question, "answer": p.answer,
            "answer_type": p.answer_type, "numeric_values": p.numeric_values, "key_points": p.key_points,
            "hints": p.hints, "explanation": p.explanation, "requires_explanation": p.requires_explanation}


def verify(key: str) -> dict:
    return {"values": PROBLEMS[key].numeric_values}


def grader(verdict: str, confidence: str = "high", misconception: str = "", tag: str = "") -> dict:
    return {"verdict": verdict, "confidence": confidence, "misconception": misconception,
            "weakness_tag": tag, "explanation_quality": -1}


class EngineTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(connect(":memory:"))
        self.addCleanup(self.repo.conn.close)
        self.learner = self.repo.get_or_create_learner("高橋")
        self.sid = self.repo.create_session(self.learner.id, "teacher")

    def engine(self, replies=(), json_replies=()) -> TeacherEngine:
        self.backend = FakeBackend(list(replies), list(json_replies))
        return TeacherEngine(self.backend, self.repo, self.learner, self.sid)

    def problem_row(self, problem_id: int):
        return self.repo.conn.execute("SELECT * FROM problems WHERE id = ?", (problem_id,)).fetchone()


class FlowTest(EngineTestBase):
    def test_start_shows_question_without_answer(self):
        e = self.engine(json_replies=[gen("derivative"), verify("derivative")])
        reply = e.start("微分を学びたい")
        self.assertIn("【問題】(数学 / 微分積分・基本)", reply.text)
        self.assertIn(PROBLEMS["derivative"].question, reply.text)
        self.assertFalse(PROBLEMS["derivative"].leak_check(reply.text).leaked)
        self.assertTrue(e.active)
        self.assertEqual(self.problem_row(e.problem.id)["status"], "open")

    def test_correct_answer_scores_and_moves_on(self):
        e = self.engine(["よく計算できました。"],
                        [gen("derivative"), verify("derivative"), gen("integral"), verify("integral")])
        e.start("微分")
        first = e.problem
        reply = e.answer("9")
        self.assertTrue(reply.text.startswith("判定: 正解\n"))
        self.assertEqual(reply.problem_score.score, 100.0)
        self.assertIn("[この問題] 100点", reply.text)
        self.assertIn("暫定", reply.text)  # 1問だけなので理解度は暫定
        self.assertIn(PROBLEMS["integral"].question, reply.text)  # 次の問題
        self.assertEqual(self.problem_row(first.id)["status"], "solved")
        self.assertEqual(self.problem_row(first.id)["scoring_version"], "v2")

    def test_ai_leaking_answer_is_blocked(self):
        """AI が正解を先に言ってしまうケース: 2回とも漏らしたら定型文に差し替える。"""
        e = self.engine(["惜しいです。答えは 9 ですよ。", "f'(2) = 9 になりますね。"],
                        [gen("derivative"), verify("derivative"), grader("incorrect")])
        e.start("微分")
        reply = e.answer("12")
        self.assertEqual(reply.leak_events, 2)
        self.assertIn(FALLBACK_COMMENTS["incorrect"], reply.text)
        self.assertFalse(PROBLEMS["derivative"].leak_check(reply.text, "12").leaked)
        self.assertTrue(reply.text.startswith("判定: 不正解"))

    def test_leak_rewrite_succeeds(self):
        e = self.engine(["答えは 9 です。", "微分の公式をもう一度確かめてみましょう。"],
                        [gen("derivative"), verify("derivative"), grader("incorrect")])
        e.start("微分")
        reply = e.answer("12")
        self.assertEqual(reply.leak_events, 1)
        self.assertIn("微分の公式をもう一度確かめてみましょう。", reply.text)

    def test_feedback_llm_never_receives_the_answer(self):
        """採点と会話の分離: フィードバックを書く LLM には、正解・解説・採点ポイントを渡さない。"""
        p = PROBLEMS["grammar"]
        e = self.engine(["時制に注目しましょう。", "惜しいです。"],
                        [gen("grammar"), grader("incorrect"), grader("partial")])
        e.start("英文法")
        e.answer("goed")
        e.answer("goes")
        self.assertEqual(len(self.backend.chat_calls), 2)
        for call in self.backend.chat_calls:
            sent = "\n".join(m["content"] for m in call)
            self.assertNotIn("went", sent)
            self.assertNotIn(p.explanation, sent)
            for point in p.key_points:
                self.assertNotIn(point, sent)

    def test_hint_then_retry(self):
        e = self.engine(["もう一度確かめましょう。", "できました。"],
                        [gen("derivative"), verify("derivative"), grader("incorrect"),
                         gen("integral"), verify("integral")])
        e.start("微分")
        self.assertIn("ヒント 残り3つ", e.answer("12").text)
        hint = e.hint()
        self.assertEqual(hint.text, f"ヒント 1/3: {PROBLEMS['derivative'].hints[0]}")
        reply = e.answer("9")
        self.assertEqual(reply.problem_score.score, 72.2)  # 100 × 0.85(再回答) × 0.85(ヒント1つ)

    def test_dont_know_gives_hint_without_llm(self):
        e = self.engine(json_replies=[gen("quadratic"), verify("quadratic")])
        e.start("二次関数")
        reply = e.answer("わかりません")
        self.assertTrue(reply.text.startswith("判定: 分からない"))
        self.assertIn("ヒント 1/3", reply.text)
        self.assertEqual(e.problem.hints_used, 1)
        self.assertEqual(self.backend.chat_calls, [])

    def test_hints_run_out(self):
        e = self.engine(json_replies=[gen("quadratic"), verify("quadratic")])
        e.start("二次関数")
        for _ in range(3):
            e.hint()
        self.assertIn("これ以上のヒントはありません", e.hint().text)

    def test_max_attempts_then_reveal(self):
        e = self.engine(["a", "b", "c"], [gen("circuit"), verify("circuit")] + [grader("incorrect")] * 3)
        e.start("電気回路")
        replies = [e.answer(x) for x in ["0.5 A", "10 A", "5 A"]]
        self.assertNotIn("/answer", replies[1].text.split("(/hint")[0])
        self.assertIn("/answer", replies[2].text)
        problem_id = e.problem.id
        reveal = e.reveal()
        self.assertIn("【解答】2 A", reveal.text)
        self.assertIn("【解説】", reveal.text)
        self.assertEqual(reveal.problem_score.score, 0.0)
        row = self.problem_row(problem_id)
        self.assertEqual((row["status"], row["score"]), ("revealed", 0.0))
        self.assertFalse(e.active)

    def test_next_without_answer_is_not_scored(self):
        e = self.engine(json_replies=[gen("grammar"), gen("reading")])
        e.start("英語")
        first = e.problem.id
        reply = e.next()
        self.assertIn("スキップ", reply.text)
        self.assertIn(PROBLEMS["reading"].question, reply.text)
        row = self.problem_row(first)
        self.assertEqual(row["status"], "skipped")
        self.assertIsNone(row["score"])

    def test_dispute_removes_wrong_grade(self):
        e = self.engine(["いいですね。"], [gen("grammar"), grader("correct", "medium"), LLMError("x"), LLMError("y")])
        e.start("英文法")
        problem_id = e.problem.id
        reply = e.answer("goes")  # AI が誤って正解と判定したとする
        self.assertIn("採点の確からしさ: 中", reply.text)
        self.assertEqual(self.problem_row(problem_id)["score"], 100.0)
        e.dispute()
        self.assertIsNone(self.problem_row(problem_id)["score"])
        self.assertEqual(self.repo.get_attempts(problem_id)[0].disputed, True)

    def test_ungraded_answer_is_not_counted(self):
        e = self.engine(json_replies=[gen("grammar"), LLMError("x"), LLMError("y")])
        e.start("英文法")
        reply = e.answer("went")
        self.assertIn("採点できませんでした", reply.text)
        self.assertTrue(e.active)
        self.assertFalse(e.problem.attempts[0].counted)

    def test_feedback_llm_down_uses_fallback(self):
        e = self.engine([], [gen("derivative"), verify("derivative"), grader("incorrect")])
        e.start("微分")
        reply = e.answer("12")  # FakeBackend の chat 台本が空 → LLMError
        self.assertIn(FALLBACK_COMMENTS["incorrect"], reply.text)

    def test_generation_failure_is_reported(self):
        e = self.engine(json_replies=[LLMError("x"), LLMError("y")])
        reply = e.start("微分")
        self.assertIn("問題を作れませんでした", reply.text)
        self.assertFalse(e.active)

    def test_unverified_problem_is_flagged(self):
        e = self.engine(json_replies=[gen("derivative"), {"values": [7]}] * 3)
        reply = e.start("微分")
        self.assertIn("AI の検算と一致しませんでした", reply.text)
        self.assertIs(e.problem.verified, False)

    def test_repeated_question_is_regenerated(self):
        e = self.engine(json_replies=[gen("grammar"), gen("grammar"), gen("reading")])
        e.start("英語")
        reply = e.next()  # 2回目の生成で同じ問題が返ってきても、プログラムで弾いて作り直す
        self.assertIn(PROBLEMS["reading"].question, reply.text)

    def test_verification_mismatch_triggers_regeneration(self):
        e = self.engine(json_replies=[gen("derivative"), {"values": [7]}, gen("integral"), verify("integral")])
        e.start("微分積分")
        self.assertIs(e.problem.verified, True)
        self.assertEqual(e.problem.question, PROBLEMS["integral"].question)

    def test_resume_restores_open_problem(self):
        e = self.engine(json_replies=[gen("derivative"), verify("derivative")])
        e.start("微分")
        e.hint()
        resumed = TeacherEngine(FakeBackend(), self.repo, self.learner, self.sid)
        self.assertTrue(resumed.active)
        self.assertEqual(resumed.problem.question, PROBLEMS["derivative"].question)
        self.assertEqual(resumed.problem.hints_used, 1)

    def test_mastery_accumulates_across_problems(self):
        e = self.engine(["ok"] * 3, [gen("derivative"), verify("derivative"), gen("integral"), verify("integral"),
                                     grader("incorrect"), gen("derivative"), verify("derivative")])
        e.start("微分")
        e.answer("9")       # 100点
        e.answer("12")      # 不正解
        e.reveal()          # 0点
        [m] = self.repo.mastery_v2(self.learner.id)
        self.assertEqual((m.subject, m.unit, m.problems), ("数学", "微分積分", 2))
        self.assertEqual(m.score, 44.4)  # (1×0 + 0.8×100) / 1.8


class WeaknessTest(EngineTestBase):
    def test_short_weakness_tag_is_recorded(self):
        e = self.engine(["a", "b"], [gen("grammar"), grader("incorrect", tag="不規則動詞の過去形"),
                                     grader("incorrect", tag="went の使い方")])  # 2つ目は正解を含むので捨てる
        e.start("英文法")
        e.answer("goed")
        e.answer("goes")
        problem_id = e.problem.id
        self.assertEqual([a.weakness for a in self.repo.get_attempts(problem_id)], ["不規則動詞の過去形", ""])
        e.reveal()
        self.assertEqual([w.note for w in self.repo.get_weaknesses(self.learner.id)], ["不規則動詞の過去形"])


class FeedbackPromptTest(unittest.TestCase):
    def test_prompt_has_question_and_verdict_only(self):
        p = PROBLEMS["reading"]
        msgs = build_feedback_messages(p, Attempt("私は東京に住んでいる", "partial", "medium", "llm",
                                                  misconception="期間の表現が抜けている"))
        sent = "\n".join(m["content"] for m in msgs)
        self.assertIn(p.question, sent)
        self.assertIn("partial", sent)
        self.assertIn("期間の表現が抜けている", sent)
        self.assertNotIn(p.answer, sent)
        self.assertNotIn(p.explanation, sent)


if __name__ == "__main__":
    unittest.main()
