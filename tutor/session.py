"""TutorSession: 1つの学習セッションの司令塔。

- 質問・解説・添削・ヒントの4モード: プロンプト(モード + 学習者プロフィール + 参考資料)を組み立てて会話する。
- 先生モード: TeacherEngine に任せる(問題生成 → 採点 → 正解を渡さないフィードバック)。
画面(CLI など)とは独立しているので、他のメンバーが作る UI からもこのクラスをそのまま呼べる。
"""
from dataclasses import dataclass
from typing import Iterator

from .assessment import AssessmentResult, assess, blend_score, to_json
from .llm import LLMBackend, Message
from .modes import MAX_HINT_LEVEL, MODE_SPECS, Mode, mode_reminder, system_prompt
from .profile import LEVELS, build_profile_prompt
from .retrieval import NullRetriever, Retriever
from .store import Learner, Mastery, Repository
from .teacher.engine import TeacherEngine, TeacherReply

MAX_HISTORY = 20     # LLM に渡す直近の発言数(小さいモデルの文脈長に合わせる)
TEACHER_COMMANDS = ("hint", "answer", "next", "dispute")


@dataclass(frozen=True)
class AssessmentOutcome:
    result: AssessmentResult
    mastery_score: float  # 移動平均で更新した後の理解度(旧方式の系統)


class TutorSession:
    def __init__(
        self,
        backend: LLMBackend,
        repo: Repository,
        learner: Learner,
        *,
        mode: Mode = Mode.QUESTION,
        session_id: int | None = None,
        retriever: Retriever | None = None,
        temperature: float | None = None,
        max_history: int = MAX_HISTORY,
        grader: LLMBackend | None = None,
        leak_judge: bool = False,
        check_text_answers: bool = False,
    ):
        self.backend = backend
        self.grader = grader or backend
        self.repo = repo
        self.learner = learner
        self.retriever = retriever or NullRetriever()
        self.temperature = temperature
        self.max_history = max_history
        self.mode = mode
        self.history: list[Message] = []
        self.hint_level = 1
        self.assessed_upto = 0  # history のこの位置より前は評価済み(同じ答えを二重に数えない)
        self.last_teacher_reply: TeacherReply | None = None
        if session_id is None:
            self.session_id = repo.create_session(learner.id, mode.value)
        else:
            self._load(session_id)
        self.teacher = TeacherEngine(backend, repo, learner, self.session_id, grader=self.grader,
                                     profile_text=self.profile_prompt, level_text=self._level_text,
                                     leak_judge=leak_judge, check_text_answers=check_text_answers)

    # --- セッション管理 -----------------------------------------------
    def _load(self, session_id: int) -> None:
        if not self.repo.session_belongs_to(session_id, self.learner.id):
            raise ValueError(f"セッション {session_id} が見つかりません")
        stored = self.repo.get_messages(session_id)
        self.session_id = session_id
        self.history = [{"role": m.role, "content": m.content} for m in stored]
        self.assessed_upto = len(self.history)  # 再開前の会話は評価の対象にしない
        if stored:
            self.mode = Mode(stored[-1].mode)

    def new_session(self) -> None:
        self.session_id = self.repo.create_session(self.learner.id, self.mode.value)
        self.history = []
        self.hint_level = 1
        self.assessed_upto = 0
        self.teacher.bind(self.session_id)

    def resume(self, session_id: int) -> None:
        self._load(session_id)
        self.hint_level = 1
        self.teacher.bind(self.session_id)

    def set_mode(self, mode: Mode) -> None:
        if mode != self.mode:
            self.mode = mode
            self.hint_level = 1

    def set_hint_level(self, level: int) -> None:
        if not 1 <= level <= MAX_HINT_LEVEL:
            raise ValueError(f"ヒント段階は 1〜{MAX_HINT_LEVEL} で指定してください")
        self.hint_level = level

    def refresh_learner(self, learner: Learner) -> None:
        self.learner = learner
        self.teacher.learner = learner

    # --- 学習者プロフィール ---------------------------------------------
    def mastery_for_profile(self) -> list[Mastery]:
        """単元ごとの理解度。新方式(v2)の記録がある単元はそれを、ない単元は旧方式を使う。"""
        v2 = self.repo.mastery_v2(self.learner.id)
        seen = {(m.subject, m.unit) for m in v2}
        merged = [Mastery(m.subject, m.unit, m.score, m.problems, "") for m in v2]
        merged += [m for m in self.repo.get_mastery(self.learner.id) if (m.subject, m.unit) not in seen]
        return sorted(merged, key=lambda m: m.score)

    def profile_prompt(self) -> str:
        return build_profile_prompt(self.learner, self.mastery_for_profile(),
                                    self.repo.get_weaknesses(self.learner.id))

    def _level_text(self) -> str:
        return LEVELS.get(self.learner.level, LEVELS["standard"])

    # --- 対話 ---------------------------------------------------------
    def build_messages(self, user_text: str) -> list[Message]:
        parts = [system_prompt(self.mode, self.hint_level), self.profile_prompt()]
        docs = self.retriever.retrieve(user_text)
        if docs:
            refs = "\n".join(f"- {d}" for d in docs)
            parts.append(f"【参考資料】次の資料を優先して使い、資料にないことは推測と明示してください。\n{refs}")
        system: Message = {"role": "system", "content": "\n\n".join(parts)}
        reminder: Message = {"role": "system", "content": mode_reminder(self.mode, self.hint_level)}
        recent = self.history[-self.max_history :] if self.max_history > 0 else []
        return [system, *recent, reminder, {"role": "user", "content": user_text}]

    def ask(self, user_text: str) -> Iterator[str]:
        """返答を断片ごとに yield する。最後まで受け取れたときだけ会話を保存する。"""
        text = user_text.strip()
        if not text:
            raise ValueError("メッセージが空です")
        if self.mode is Mode.TEACHER:
            # 先生モードは、正解の漏えい検査を終えてから表示するため、ストリーミングしない
            reply = self.teacher.handle(text)
            self.last_teacher_reply = reply
            self._save_turn(text, reply.text)
            yield reply.text
            return

        temperature = self.temperature if self.temperature is not None else MODE_SPECS[self.mode].temperature
        messages = self.build_messages(text)
        parts: list[str] = []
        for chunk in self.backend.chat_stream(messages, temperature=temperature):
            parts.append(chunk)
            yield chunk
        self._save_turn(text, "".join(parts).strip())
        if self.mode is Mode.HINT:
            self.hint_level = min(self.hint_level + 1, MAX_HINT_LEVEL)

    def teacher_command(self, name: str) -> TeacherReply:
        """先生モードのコマンド(hint / answer / next / dispute)。結果は会話として保存する。"""
        if name not in TEACHER_COMMANDS:
            raise ValueError(f"先生モードのコマンドではありません: {name}")
        handler = {"hint": self.teacher.hint, "answer": self.teacher.reveal,
                   "next": self.teacher.next, "dispute": self.teacher.dispute}[name]
        reply = handler()
        self.last_teacher_reply = reply
        self._save_turn(f"/{name}", reply.text)
        return reply

    def _save_turn(self, user: str, assistant: str) -> None:
        self.repo.add_turn(self.session_id, self.mode.value, user, assistant)
        self.history += [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]

    # --- 会話全体の評価(/eval。先生モード以外で使う旧方式の系統) ---------
    def _known_topics(self) -> list[tuple[str, str]]:
        """このセッションの単元を先頭にして、記録済みの (教科, 単元) を返す。"""
        topics = [(m.subject, m.unit) for m in self.mastery_for_profile()]
        current = self.repo.get_session_topic(self.session_id)
        if current in topics:
            topics.remove(current)
            topics.insert(0, current)
        return topics

    def unassessed_history(self) -> list[Message]:
        """前回の評価より後の会話。最初の答えが何への答えか分かるよう、直前の先生の発言を1つ含める。"""
        start = max(0, self.assessed_upto - 1)
        return self.history[start:][-self.max_history :]

    def evaluate(self) -> AssessmentOutcome | None:
        """前回の評価以降の会話で理解度を評価し、記録する。評価できなければ None。"""
        evaluated = assess(self.grader, self.unassessed_history(), self._known_topics())
        if evaluated is None:
            return None
        result, raw = evaluated
        current = self.repo.get_mastery(self.learner.id, result.subject, result.unit)
        new_score = blend_score(current[0].score if current else None, result.score)
        self.repo.save_assessment(
            learner_id=self.learner.id,
            session_id=self.session_id,
            subject=result.subject,
            unit=result.unit,
            score=result.score,
            new_mastery_score=new_score,
            weaknesses=result.weaknesses,
            rationale=result.rationale,
            raw_json=to_json(raw),
        )
        self.assessed_upto = len(self.history)
        return AssessmentOutcome(result, new_score)
