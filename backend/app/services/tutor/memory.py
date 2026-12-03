"""長い会話の要約（記憶の圧縮）。

会話が長くなると、全部を AI に渡せなくなる（文脈の長さに上限があるため）。
そこで古い部分を要約して conversations.summary に保存し、次からは
「要約＋直近の会話」を渡す。人間のノートの「まとめ」と同じ発想。
"""

import logging

from sqlalchemy.orm import Session

from app.models import Conversation, Message
from app.services.llm.base import ChatMessage, LLMClient, LLMError
from app.services.tutor.prompts import load_prompt

log = logging.getLogger(__name__)

# 要約していない部分がこの文字数を超えたら要約する
SUMMARY_TRIGGER_CHARS = 7000
# 直近のこの件数は要約せず、そのまま残す
KEEP_RECENT = 6


def unsummarized(conversation: Conversation) -> list[Message]:
    after = conversation.summarized_until_id or 0
    return [m for m in conversation.messages if m.id > after]


async def maybe_summarize(db: Session, llm: LLMClient, model: str, conversation: Conversation) -> bool:
    pending = unsummarized(conversation)
    if sum(len(m.content) for m in pending) < SUMMARY_TRIGGER_CHARS or len(pending) <= KEEP_RECENT:
        return False

    old = pending[:-KEEP_RECENT]
    transcript = "\n\n".join(
        f"{'学生' if m.role == 'user' else 'AI'}：{m.content[:1500]}" for m in old
    )
    if conversation.summary:
        transcript = f"（これまでの要約）\n{conversation.summary}\n\n（続きの会話）\n{transcript}"

    try:
        summary = await llm.chat_text(
            model,
            [ChatMessage("system", load_prompt("summarize")), ChatMessage("user", transcript)],
        )
    except LLMError as e:
        log.warning("summarize failed: %s", e)
        return False
    if not summary:
        return False

    conversation.summary = summary[:2000]
    conversation.summarized_until_id = old[-1].id
    db.commit()
    return True
