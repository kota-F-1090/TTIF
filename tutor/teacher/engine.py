"""先生モードの進行役(TeacherEngine)。

流れ:
    学びたい内容を受け取る → 問題を出す → 回答を受け取る → 採点(grading)
    → フィードバック(feedback、正解は渡さない) → 漏えい検査
    → 正解なら点数を記録して次の問題 / 不正解なら再回答(/hint で段階ヒント)
    → 規定回数まちがえたら /answer(解答を見る)か /next(次の問題)を案内

判定・点数・ヒント・問題文の表示はプログラムが組み立て、LLM に書かせるのは短いコメントだけにする。
"""
from dataclasses import dataclass
from typing import Callable

from ..llm import LLMBackend, LLMError
from ..store import Learner, Repository
from .feedback import FALLBACK_COMMENTS, generate_comment
from .grading import VERDICT_LABELS, Attempt, grade_answer
from .problem import Problem, generate_problem
from .scoring import SCORING_VERSION, ProblemScore, UnitMastery, next_difficulty, score_problem

MAX_ATTEMPTS = 3  # これだけ数えられる回答をしても正解できなければ、解答表示か次の問題を案内する
CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}
DIFFICULTY_LABELS = {1: "基本", 2: "標準", 3: "応用"}


@dataclass
class TeacherReply:
    text: str
    attempt: Attempt | None = None
    problem_score: ProblemScore | None = None
    mastery: UnitMastery | None = None
    leak_events: int = 0


class TeacherEngine:
    def __init__(self, backend: LLMBackend, repo: Repository, learner: Learner, session_id: int, *,
                 grader: LLMBackend | None = None, profile_text: Callable[[], str] = lambda: "",
                 level_text: Callable[[], str] = lambda: "", max_attempts: int = MAX_ATTEMPTS,
                 leak_judge: bool = False, check_text_answers: bool = False):
        self.backend = backend
        self.grader = grader or backend
        self.repo = repo
        self.learner = learner
        self.profile_text = profile_text
        self.level_text = level_text
        self.max_attempts = max_attempts
        self.leak_judge = leak_judge  # True なら、採点用 LLM でもフィードバックの漏えいを確かめる
        self.check_text_answers = check_text_answers  # True なら、文章の問題の正解も LLM で確かめる
        self.bind(session_id)

    # --- 状態 ---------------------------------------------------------
    def bind(self, session_id: int) -> None:
        """セッションに結びつける。再開時は、終わっていない問題をそのまま続ける。"""
        self.session_id = session_id
        latest = self.repo.latest_problem(session_id)
        self.problem: Problem | None = latest if latest and latest.status == "open" else None
        self.last_problem: Problem | None = latest
        self.topic: str | None = latest.topic if latest else None
        self.difficulty = latest.difficulty if latest else 1
        self._last_score: ProblemScore | None = None

    @property
    def active(self) -> bool:
        return self.problem is not None

    # --- 入口 ---------------------------------------------------------
    def handle(self, text: str) -> TeacherReply:
        """問題に取り組み中なら回答として、そうでなければ学びたい内容として扱う。"""
        if self.problem is None:
            return self.start(text)
        return self.answer(text)

    def start(self, topic: str) -> TeacherReply:
        self.topic = topic.strip()
        self.difficulty = 1
        self._last_score = None
        return TeacherReply(self._new_problem())

    def answer(self, text: str) -> TeacherReply:
        p = self.problem
        if p is None:
            return TeacherReply("(いまは問題がありません。学びたい内容を入力してください)")
        attempt = grade_answer(self.grader, p, text)
        attempt.id = self.repo.add_attempt(p.id, attempt, p.hints_used)
        p.attempts.append(attempt)

        if attempt.verdict == "ungraded":
            return TeacherReply("(採点できませんでした。接続を確かめて、もう一度答えを送ってください。"
                                "この回答は点数に数えていません)", attempt)

        lines = [self._verdict_line(attempt)]
        try:
            comment, leaks = generate_comment(self.backend, p, attempt, self.profile_text(),
                                              judge=self.grader if self.leak_judge else None)
        except LLMError:
            comment, leaks = FALLBACK_COMMENTS.get(attempt.verdict, ""), 0
        lines.append(comment)
        reply = TeacherReply("", attempt, leak_events=leaks)

        if attempt.verdict == "correct":
            reply.problem_score, reply.mastery = self._close("solved")
            lines.append(self._score_line(reply.problem_score, reply.mastery))
            lines.append(self._next_problem_text())
        elif attempt.verdict == "dont_know" and p.hints_used < len(p.hints):
            lines.append(self._take_hint())
            lines.append("ヒントをもとに、もう一度答えてみてください。")
        elif self._counted_attempts() >= self.max_attempts:
            lines.append("(解答を見るには /answer、別の問題に進むには /next を入力してください。"
                         "もう一度答えてもかまいません)")
        else:
            left = len(p.hints) - p.hints_used
            lines.append(f"もう一度答えてみてください。(/hint でヒント 残り{left}つ)" if left
                         else "もう一度答えてみてください。(/answer で解答を見られます)")
        reply.text = "\n".join(line for line in lines if line)
        return reply

    def hint(self) -> TeacherReply:
        if self.problem is None:
            return TeacherReply("(いまは問題がありません)")
        if self.problem.hints_used >= len(self.problem.hints):
            return TeacherReply("(これ以上のヒントはありません。/answer で解答を見られます)")
        return TeacherReply(self._take_hint())

    def reveal(self) -> TeacherReply:
        p = self.problem
        if p is None:
            return TeacherReply("(いまは問題がありません)")
        score, mastery = self._close("revealed")
        lines = [f"【解答】{p.answer}"]
        if p.explanation:
            lines.append(f"【解説】{p.explanation}")
        lines.append("(この問題は 0 点として記録しました。/next で次の問題に進めます)")
        return TeacherReply("\n".join(lines), problem_score=score, mastery=mastery)

    def next(self) -> TeacherReply:
        if self.topic is None:
            return TeacherReply("(まず、学びたい内容を入力してください)")
        score = mastery = None
        prefix = ""
        if self.problem is not None:
            score, mastery = self._close("skipped")
            prefix = "(前の問題はスキップしました)\n" if score is None else (
                f"(前の問題はここまでの回答で採点しました: {score.score:.0f}点)\n")
        return TeacherReply(prefix + self._next_problem_text(), problem_score=score, mastery=mastery)

    def dispute(self) -> TeacherReply:
        """直前の採点に異議を申し立て、その回答を点数に数えないようにする。"""
        p = self.problem or self.last_problem
        target = next((a for a in reversed(p.attempts) if a.counted), None) if p else None
        if p is None or target is None:
            return TeacherReply("(異議を申し立てられる採点がありません)")
        self.repo.set_attempt_disputed(target.id)
        target.disputed = True
        text = f"(直前の採点「{VERDICT_LABELS[target.verdict]}」を記録から除外しました。"
        if p.status != "open":
            self.repo.rescore_problem(p.id, self._score(p))
            text += "問題の点数も計算し直しました。"
        return TeacherReply(text + ")")

    # --- 内部 ---------------------------------------------------------
    def _counted_attempts(self) -> int:
        return sum(1 for a in self.problem.attempts if a.counted) if self.problem else 0

    def _take_hint(self) -> str:
        p = self.problem
        hint = p.hints[p.hints_used]
        p.hints_used += 1
        self.repo.set_hints_used(p.id, p.hints_used)
        return f"ヒント {p.hints_used}/{len(p.hints)}: {hint}"

    def _score(self, p: Problem) -> ProblemScore | None:
        return score_problem(p.attempts, hints_used=p.hints_used, revealed=p.status == "revealed",
                             requires_explanation=p.requires_explanation)

    def _close(self, status: str) -> tuple[ProblemScore | None, UnitMastery | None]:
        p = self.problem
        p.status = status
        score = self._score(p)
        weaknesses = []
        for a in p.attempts:
            if a.counted and a.verdict != "correct" and a.weakness and a.weakness not in weaknesses:
                weaknesses.append(a.weakness)
        self.repo.close_problem(p.id, status, score, SCORING_VERSION, self.learner.id, weaknesses[:2])
        self.last_problem, self.problem = p, None
        mastery = next((m for m in self.repo.mastery_v2(self.learner.id)
                        if (m.subject, m.unit) == (p.subject, p.unit)), None)
        self._last_score = score
        return score, mastery

    def _new_problem(self) -> str:
        known = [(m.subject, m.unit) for m in self.repo.mastery_v2(self.learner.id)]
        weak = [w.note for w in self.repo.get_weaknesses(self.learner.id, limit=3)]
        try:
            p = generate_problem(self.backend, topic=self.topic, difficulty=self.difficulty,
                                 level_text=self.level_text(), avoid=self.repo.session_questions(self.session_id),
                                 known_topics=known, weaknesses=weak, check_text=self.check_text_answers)
        except LLMError as e:
            return f"(問題を作れませんでした: {e} /next でもう一度試せます)"
        p.id = self.repo.create_problem(self.session_id, self.learner.id, p)
        self.problem = p
        lines = [f"【問題】({p.subject} / {p.unit}・{DIFFICULTY_LABELS[p.difficulty]})", p.question]
        if p.verified is False:
            lines.append("(注意: この問題の正解は AI の検算と一致しませんでした。採点は参考扱いになります)")
        lines.append("(答えを入力してください。/hint ヒント  /answer 解答を見る  /next 別の問題)")
        return "\n".join(lines)

    def _next_problem_text(self) -> str:
        last = self.last_problem
        mastery = None
        if last is not None:
            mastery = next((m for m in self.repo.mastery_v2(self.learner.id)
                            if (m.subject, m.unit) == (last.subject, last.unit)), None)
        self.difficulty = next_difficulty(mastery, self._last_score, self.difficulty)
        return self._new_problem()

    @staticmethod
    def _verdict_line(a: Attempt) -> str:
        line = f"判定: {VERDICT_LABELS[a.verdict]}"
        if a.confidence != "high":
            line += f"(採点の確からしさ: {CONFIDENCE_LABELS[a.confidence]}。違うと思ったら /dispute)"
        return line

    @staticmethod
    def _score_line(score: ProblemScore | None, mastery: UnitMastery | None) -> str:
        if score is None:
            return ""
        line = f"[この問題] {score.score:.0f}点"
        if mastery is not None:
            line += f" / [{mastery.subject} / {mastery.unit} の理解度] {mastery.score:.0f}点"
            line += f"({mastery.problems}問{'・暫定' if mastery.provisional else ''})"
        return line
