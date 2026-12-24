"""出題モードの1往復を進める(SSE)。

流れ:
  学びたい内容 → AI が問題を作る(正解は検算し、学生には見せない)
  → 学生の回答 → 採点(ルール + 採点用 AI) → 短いコメント(正解を漏らしていないか検査)
  → 1問終わったら点数を単元の理解度・苦手分野に反映

問題・回答・採点の詳しい記録は、tutor パッケージの SQLite(データフォルダの drill.db)に保存する。
画面に出す会話は、ほかのモードと同じく conversations / messages テーブルに保存する。

画面には次の SSE イベントを送る(chat.py と同じ形)：
  user_message / assistant_message / error / done
出題モードの返答は、答えの漏えい検査を終えてから出すため、少しずつ(delta)は送らない。
"""

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.db import SessionLocal
from app.models import Conversation, Message
from app.services.app_settings import get_eval_model, get_model
from app.services.learner.profile import LEVEL_INSTRUCTIONS, LearnerProfile, build_profile
from app.services.learner.updater import apply_drill_result
from app.services.llm.base import LLMClient, LLMError

from . import _REPO_ROOT  # noqa: F401  (tutor パッケージを import できるようにする)
from tutor.llm import LLMBackend  # noqa: E402
from tutor.llm.ollama import OllamaBackend  # noqa: E402
from tutor.store import Repository  # noqa: E402
from tutor.store.db import connect  # noqa: E402
from tutor.teacher.engine import TeacherEngine, TeacherReply  # noqa: E402

log = logging.getLogger(__name__)

LEARNER_NAME = "default"  # このアプリは1人で使う前提
DRILL_ACTIONS = {"hint": "ヒントをください", "answer": "解答を見せてください",
                 "next": "次の問題をください", "dispute": "今の採点はおかしいと思います"}
DEFAULT_TITLE = "新しい会話"


def drill_db_path() -> str:
    return str(settings.data_dir / "drill.db")


def make_backend(model: str) -> LLMBackend:
    """tutor 側の LLM(標準ライブラリの urllib で Ollama を呼ぶ)。テストではここを差し替える。"""
    return OllamaBackend(model=model, url=settings.ollama_url)


# ---- CLI 向けの文言を、Web 画面のボタンに合わせて言い換える ----
_WEB_PHRASES = [
    (re.compile(r"\(答えを入力してください。/hint.*?\)"), "(答えを入力してください。下のボタンでヒント・解答・別の問題を選べます)"),
    (re.compile(r"/hint で?"), "「ヒント」ボタンで"),
    (re.compile(r"/answer で?"), "「解答を見る」ボタンで"),
    (re.compile(r"/next で?"), "「次の問題」ボタンで"),
    (re.compile(r" ?/dispute"), "「採点に異議」ボタンへ"),
]


def to_web_text(text: str) -> str:
    for pattern, repl in _WEB_PHRASES:
        text = pattern.sub(repl, text)
    # Markdown では1つの改行は無視されるので、行ごとに改行させる
    return "  \n".join(text.splitlines())


def profile_text(profile: LearnerProfile) -> str:
    lines = ["【この学習者について】", LEVEL_INSTRUCTIONS[profile.level]]
    if profile.weak_points:
        lines.append("苦手: " + "、".join(w.description for w in profile.weak_points))
    return "\n".join(lines)


def topic_text(profile: LearnerProfile, text: str) -> str:
    """画面で選んだ教科・単元を、学びたい内容に添える。"""
    scope = "・".join(x for x in (profile.subject_name, profile.unit_name) if x)
    return f"{scope}: {text}" if scope else text


@dataclass
class DrillOutcome:
    reply: TeacherReply
    session_id: int
    state: dict[str, Any]
    weaknesses: list[str] = field(default_factory=list)


def run_engine(
    *,
    session_id: int | None,
    action: str | None,
    text: str,
    profile: LearnerProfile,
    backend: LLMBackend,
    grader: LLMBackend,
    db_path: str,
) -> DrillOutcome:
    """TeacherEngine を1回動かす(同期処理。スレッドで呼ぶ)。"""
    conn = connect(db_path)
    try:
        repo = Repository(conn)
        learner = repo.get_or_create_learner(LEARNER_NAME)
        if session_id is None or not repo.session_belongs_to(session_id, learner.id):
            session_id = repo.create_session(learner.id, "teacher")
        engine = TeacherEngine(
            backend, repo, learner, session_id, grader=grader,
            profile_text=lambda: profile_text(profile),
            level_text=lambda: LEVEL_INSTRUCTIONS[profile.level],
            leak_judge=True, check_text_answers=True,
        )
        handlers: dict[str | None, Callable[[], TeacherReply]] = {
            "hint": engine.hint, "answer": engine.reveal, "next": engine.next, "dispute": engine.dispute,
        }
        if action is not None:
            reply = handlers[action]()
        elif engine.active:
            reply = engine.answer(text)
        else:
            reply = engine.start(topic_text(profile, text))

        weaknesses: list[str] = []
        if reply.problem_score is not None and engine.last_problem is not None:
            for a in engine.last_problem.attempts:
                if a.counted and a.verdict != "correct" and a.weakness and a.weakness not in weaknesses:
                    weaknesses.append(a.weakness)

        p = engine.problem
        state: dict[str, Any] = {
            "session_id": session_id,
            "problem_open": p is not None,
            "hints_left": len(p.hints) - p.hints_used if p else 0,
            "has_topic": engine.topic is not None,
            "can_dispute": any(a.counted for a in (p or engine.last_problem).attempts)
            if (p or engine.last_problem) else False,
        }
        if reply.attempt is not None:
            state["verdict"] = reply.attempt.verdict
            state["confidence"] = reply.attempt.confidence
        if reply.problem_score is not None:
            state["problem_score"] = round(reply.problem_score.score, 1)
        if reply.mastery is not None:
            state["unit_mastery"] = {
                "subject": reply.mastery.subject, "unit": reply.mastery.unit,
                "score": round(reply.mastery.score, 1), "problems": reply.mastery.problems,
                "provisional": reply.mastery.provisional,
            }
        return DrillOutcome(reply, session_id, state, weaknesses[:2])
    finally:
        conn.close()


def _drill_session_id(conv: Conversation) -> int | None:
    for m in reversed(conv.messages):
        sid = (m.meta or {}).get("drill", {}).get("session_id") if m.role == "assistant" else None
        if sid:
            return int(sid)
    return None


async def _models(db, llm: LLMClient) -> tuple[str, str]:
    """会話用と採点用のモデル。採点用がインストールされていなければ会話用で採点する。"""
    model, eval_model = get_model(db), get_eval_model(db)
    try:
        installed = await llm.list_models()
    except LLMError:
        return model, model
    return model, eval_model if eval_model in installed else model


def _sse(event: str, data: Any) -> str:
    from app.services.tutor.chat import sse  # 循環 import を避ける

    return sse(event, data)


def _message_json(m: Message) -> dict:
    from app.services.tutor.chat import _message_json as dump

    return dump(m)


async def run_drill_turn(
    conversation_id: int,
    *,
    content: str,
    action: str | None,
    subject_id: int | None,
    unit_id: int | None,
    llm: LLMClient,
) -> AsyncIterator[str]:
    db = SessionLocal()
    try:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            yield _sse("error", {"message": "会話が見つかりません"})
            return

        now = datetime.now(timezone.utc)
        if conv.title == DEFAULT_TITLE and not conv.messages:
            conv.title = ("出題: " + content.replace("\n", " "))[:40]
        session_id = _drill_session_id(conv)
        conv.mode, conv.subject_id, conv.unit_id, conv.updated_at = "drill", subject_id, unit_id, now
        user_msg = Message(
            conversation_id=conv.id, role="user", content=content, mode="drill",
            meta={"action": action} if action else {},
        )
        db.add(user_msg)
        db.commit()
        yield _sse("user_message", _message_json(user_msg))

        profile = build_profile(db, conv.subject_id, conv.unit_id)
        model, eval_model = await _models(db, llm)
        try:
            outcome = await asyncio.to_thread(
                run_engine,
                session_id=session_id, action=action, text=content, profile=profile,
                backend=make_backend(model), grader=make_backend(eval_model), db_path=drill_db_path(),
            )
        except Exception:
            log.exception("drill turn failed")
            db.delete(user_msg)
            db.commit()
            yield _sse("error", {"message": "出題モードでエラーが発生しました。もう一度お試しください。",
                                 "removed_message_id": user_msg.id})
            return

        meta: dict[str, Any] = {"drill": outcome.state}
        score = outcome.reply.problem_score
        if score is not None:
            meta["drill"]["result"] = apply_drill_result(
                db, score=score.score, weight=score.weight, weaknesses=outcome.weaknesses,
                subject_id=conv.subject_id, unit_id=conv.unit_id, message_id=user_msg.id,
            ).to_dict()

        assistant = Message(
            conversation_id=conv.id, role="assistant", content=to_web_text(outcome.reply.text),
            mode="drill", meta=meta,
        )
        db.add(assistant)
        db.commit()
        yield _sse("assistant_message", _message_json(assistant))
        yield _sse("done", {})
    except (asyncio.CancelledError, GeneratorExit):
        raise
    except Exception:
        log.exception("drill turn failed")
        yield _sse("error", {"message": "サーバーで予期しないエラーが発生しました。"})
    finally:
        db.close()
