import unittest

from tutor import Mode, TutorSession
from tutor.cli import Cli
from tutor.llm import FakeBackend
from tutor.store import Repository, connect

from tests.test_assessment import payload
from tests.test_teacher_engine import gen, verify

VALID = payload(["correct", "partial", "incorrect"], weaknesses=["符号"])  # 50点


class CliTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(connect(":memory:"))
        self.addCleanup(self.repo.conn.close)
        learner = self.repo.get_or_create_learner("高橋")
        self.backend = FakeBackend(["こんにちは!", "t1", "t2", "t3"], [VALID])
        self.session = TutorSession(self.backend, self.repo, learner)
        self.out: list[str] = []
        self.cli = Cli(self.session, write=self.out.append)

    def text(self) -> str:
        return "".join(self.out)

    def test_chat_prints_streamed_reply(self):
        self.assertTrue(self.cli.handle("やあ"))
        self.assertIn("AI> こんにちは!", self.text())

    def test_exit(self):
        self.assertFalse(self.cli.handle("/exit"))

    def test_mode_switch(self):
        self.cli.handle("/mode 先生")
        self.assertIs(self.session.mode, Mode.TEACHER)
        self.assertIn("先生モード", self.text())
        self.assertIn("[先生]", self.cli.prompt_label())

    def test_bad_input_shows_message_instead_of_crashing(self):
        for line in ["/mode 雑談", "/mode", "/hint x", "/level 最強", "/resume abc", "/resume 999", "/unknown"]:
            with self.subTest(line=line):
                self.assertTrue(self.cli.handle(line))
        self.assertIn("/help", self.text())

    def test_eval_in_explain_mode_and_profile(self):
        self.cli.handle("/mode 解説")
        self.cli.handle("やあ")
        self.cli.handle("/eval")
        self.assertIn("[理解度] 数学 / 二次関数: 今回 50 点(正解 1 / 3 問)", self.text())
        self.out.clear()
        self.cli.handle("/profile")
        self.assertIn("旧方式の記録", self.text())
        self.assertIn("数学 / 二次関数: 50 点(1 回評価)", self.text())
        self.assertIn("符号", self.text())

    def test_teacher_flow_through_cli(self):
        self.backend.json_replies = [gen("derivative"), verify("derivative")]
        self.cli.handle("/mode 先生")
        self.cli.handle("微分を学びたい")
        self.assertIn("(問題を作っています…)", self.text())
        self.assertIn("【問題】", self.text())
        self.cli.handle("/hint")
        self.assertIn("ヒント 1/3", self.text())
        self.cli.handle("わかりません")
        self.assertIn("(採点しています…)", self.text())
        self.assertIn("判定: 分からない", self.text())
        self.cli.handle("/answer")
        self.assertIn("【解答】9", self.text())
        self.out.clear()
        self.cli.handle("/eval")
        self.assertIn("問題ごとに自動で採点", self.text())
        self.cli.handle("/profile")
        self.assertIn("先生モードの問題から計算", self.text())
        self.assertIn("数学 / 微分積分: 0 点(1 問・暫定)", self.text())

    def test_teacher_commands_outside_teacher_mode(self):
        self.cli.handle("/answer")
        self.assertIn("先生モードのコマンド", self.text())

    def test_level_and_style(self):
        self.cli.handle("/level 上級")
        self.cli.handle("/style 例えを多めに")
        self.assertEqual(self.session.learner.level, "advanced")
        self.assertEqual(self.session.learner.style, "例えを多めに")

    def test_history_and_resume(self):
        self.cli.handle("最初の質問")
        first = self.session.session_id
        self.cli.handle("/new")
        self.out.clear()
        self.cli.handle("/history")
        self.assertIn("最初の質問", self.text())
        self.cli.handle(f"/resume {first}")
        self.assertEqual(self.session.session_id, first)
        self.assertEqual(len(self.session.history), 2)


if __name__ == "__main__":
    unittest.main()
