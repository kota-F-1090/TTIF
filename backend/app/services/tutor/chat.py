"""AI家庭教師の1往復（学生の発言 → [正誤判定] → AIの解説 → 記録）を進める。

画面には Server-Sent Events（SSE）で、次のイベントを順番に送る：
  user_message      … 保存した学生の発言
  evaluating        … 正誤判定を開始した（先生・添削モードのみ）
  evaluation        … 判定結果（解説より先に届く）
  delta             … AIの解説の断片（少しずつ届く）
  assistant_message … 保存したAIの解説（全文。評価結果と記録内容を meta に含む）
  error             … エラー（画面にそのまま出せる日本語）
  done              … 完了

先生・添削モードで「判定 → 解説」の順にしているのは、
解説を書くモデルに判定結果を渡し、評価と解説が食い違わないようにするため。
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.db import SessionLocal
from app.models import Conversation, Message
from app.schemas.tutor import MessageOut
from app.services.app_settings import get_eval_model, get_model
from app.services.learner.profile import LearnerProfile, build_profile
from app.services.learner.updater import apply_evaluation
from app.services.llm.base import LLMClient, LLMError, ModelNotFoundError
from app.services.retrieval.base import Retriever
from app.services.tutor.context import build_messages
from app.services.tutor.evaluation import Evaluation, analysis_for_prompt, evaluate
from app.services.tutor.memory import maybe_summarize, unsummarized
from app.services.tutor.modes import MAX_HINT_STAGE, MODES

log = logging.getLogger(__name__)

DEFAULT_TITLE = "新しい会話"
EVAL_FAILED = "今回は正誤判定ができませんでした（理解度は記録していません）。"


@dataclass
class TurnRequest:
    content: str
    mode: str
    subject_id: int | None
    unit_id: int | None
    action: str | None = None


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _message_json(m: Message) -> dict:
    return MessageOut.model_validate(m).model_dump(mode="json")


def next_hint_stage(messages: list[Message], action: str | None) -> int:
    """ヒントモードで今回出す段階を決める。"""
    last = next(
        (m for m in reversed(messages) if m.role == "assistant" and m.mode == "hint"), None
    )
    prev = (last.meta or {}).get("hint_stage") if last else None
    if action == "reveal":
        return MAX_HINT_STAGE
    if action == "next_hint":
        return min((prev or 0) + 1, MAX_HINT_STAGE)
    # 普通の発言：解きかけの途中経過なら同じ段階のまま、解答を見た後なら新しい問題として段階1から
    if prev and prev < MAX_HINT_STAGE:
        return prev
    return 1


NO_CHECK_NOTE = (
    "# 採点担当による事前チェック\n"
    "今回は事前チェックを行えなかった。学生の説明に誤りがないと安易に断定せず、"
    "確信が持てない点は「教科書で確認しましょう」と促すこと。"
)


def _analysis(evaluates: str | None, evaluation: Evaluation | None, action: str | None) -> str | None:
    if not evaluates or action is not None:
        return None
    if evaluation is not None and evaluation.evaluable:
        return analysis_for_prompt(evaluation)
    if evaluation is not None:
        return None  # 説明ではない発言（質問・あいさつ等）。ふつうに応答させる
    return NO_CHECK_NOTE


async def _run_evaluation(
    llm: LLMClient,
    eval_model: str,
    fallback_model: str,
    profile: LearnerProfile,
    previous_ai_message: str | None,
    student_text: str,
) -> tuple[Evaluation | None, str | None]:
    """正誤判定を行う。判定用モデルが無ければ会話用モデルで代わりに判定する。"""
    kwargs = dict(
        subject_name=profile.subject_name,
        unit_name=profile.unit_name,
        weak_points=profile.weak_points,
        previous_ai_message=previous_ai_message,
        student_text=student_text,
    )
    try:
        return await evaluate(llm, eval_model, **kwargs), None
    except ModelNotFoundError:
        if fallback_model == eval_model:
            return None, None
        note = f"判定用モデル「{eval_model}」が見つからないため、{fallback_model} で判定しました。"
        try:
            return await evaluate(llm, fallback_model, **kwargs), note
        except ModelNotFoundError:
            return None, None


async def run_turn(
    conversation_id: int, req: TurnRequest, llm: LLMClient, retriever: Retriever
) -> AsyncIterator[str]:
    db = SessionLocal()  # ストリーミング中ずっと使うので、リクエストとは別に自前で開く
    try:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            yield sse("error", {"message": "会話が見つかりません"})
            return

        cfg = MODES[req.mode]
        model = get_model(db)
        history = unsummarized(conv)
        prev_assistant = next((m for m in reversed(conv.messages) if m.role == "assistant"), None)
        hint_stage = next_hint_stage(conv.messages, req.action) if req.mode == "hint" else None

        # ---- 1. 会話の情報を更新し、学生の発言を保存 ----
        now = datetime.now(timezone.utc)
        if conv.title == DEFAULT_TITLE and not conv.messages:
            conv.title = req.content.replace("\n", " ")[:40]
        conv.mode, conv.subject_id, conv.unit_id, conv.updated_at = (
            req.mode,
            req.subject_id,
            req.unit_id,
            now,
        )
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=req.content,
            mode=req.mode,
            meta={"action": req.action} if req.action else {},
        )
        db.add(user_msg)
        db.commit()
        yield sse("user_message", _message_json(user_msg))

        profile = build_profile(db, conv.subject_id, conv.unit_id)

        # ---- 2. 先生・添削モード：先に正誤判定 ----
        evaluation: Evaluation | None = None
        eval_payload: dict[str, Any] | None = None
        if cfg.evaluates and req.action is None:
            yield sse("evaluating", {})
            evaluation, note = await _run_evaluation(
                llm,
                get_eval_model(db),
                model,
                profile,
                prev_assistant.content if prev_assistant else None,
                req.content,
            )
            eval_payload = (
                {**evaluation.model_dump(), "model_note": note} if evaluation else {"error": EVAL_FAILED}
            )
            yield sse("evaluation", {"evaluation": eval_payload})

        # ---- 3. 文脈を組み立てて、AIの解説をストリーミング ----
        references = retriever.retrieve(
            req.content, subject_id=conv.subject_id, unit_id=conv.unit_id
        )
        messages = build_messages(
            req.mode,
            profile,
            history,
            req.content,
            summary=conv.summary,
            hint_stage=hint_stage,
            references=references,
            analysis=_analysis(cfg.evaluates, evaluation, req.action),
        )

        meta: dict[str, Any] = {}
        if hint_stage is not None:
            meta["hint_stage"] = hint_stage
        if references:
            meta["references"] = [r.source for r in references]

        parts: list[str] = []
        try:
            async for chunk in llm.chat_stream(model, messages, temperature=cfg.temperature):
                parts.append(chunk)
                yield sse("delta", {"text": chunk})
        except LLMError as e:
            if not parts:
                # 何も返ってこなかった：学生の発言も取り消し、画面で入力し直せるようにする
                db.delete(user_msg)
                db.commit()
                yield sse("error", {"message": e.message, "removed_message_id": user_msg.id})
                return
            meta["error"] = e.message
            yield sse("error", {"message": e.message})
        except (asyncio.CancelledError, GeneratorExit):
            # 画面側で「停止」された・接続が切れた：途中までの返答を保存しておく（評価は記録しない）
            if parts:
                db.add(
                    Message(
                        conversation_id=conv.id,
                        role="assistant",
                        content="".join(parts).strip(),
                        mode=req.mode,
                        meta={**meta, "interrupted": True},
                    )
                )
                db.commit()
            raise

        # ---- 4. 評価を理解度・苦手分野に反映（解説まで終わったときだけ） ----
        if evaluation is not None and eval_payload is not None:
            result = apply_evaluation(
                db,
                evaluation,
                source=cfg.evaluates or "teach",
                subject_id=conv.subject_id,
                unit_id=conv.unit_id,
                message_id=user_msg.id,
            )
            eval_payload["result"] = result.to_dict()
        if eval_payload is not None:
            meta["evaluation"] = eval_payload

        text = "".join(parts).strip() or "（返答を生成できませんでした。もう一度お試しください）"
        assistant = Message(
            conversation_id=conv.id, role="assistant", content=text, mode=req.mode, meta=meta
        )
        db.add(assistant)
        db.commit()
        yield sse("assistant_message", _message_json(assistant))

        # ---- 5. 会話が長くなったら古い部分を要約 ----
        db.expire(conv)  # 今回追加したメッセージも含めて読み直させる
        await maybe_summarize(db, llm, model, conv)

        yield sse("done", {})
    except (asyncio.CancelledError, GeneratorExit):
        raise
    except Exception:
        log.exception("tutor turn failed")
        yield sse("error", {"message": "サーバーで予期しないエラーが発生しました。"})
    finally:
        db.close()
