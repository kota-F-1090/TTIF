"""AI家庭教師（会話）の API。"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Conversation, Subject, Unit
from app.schemas.tutor import (
    ConversationCreate,
    ConversationDetail,
    ConversationSummary,
    ConversationUpdate,
    SendMessage,
)
from app.services.llm.ollama_client import OllamaClient, get_llm_client
from app.services.retrieval.base import Retriever, get_retriever
from app.services.drill.service import DRILL_ACTIONS, run_drill_turn
from app.services.tutor.chat import TurnRequest, run_turn

router = APIRouter(tags=["tutor"])


def _validate_topic(db: Session, subject_id: int | None, unit_id: int | None) -> None:
    """教科・単元が実在し、単元がその教科のものかを確認する。"""
    if subject_id is not None and db.get(Subject, subject_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "教科が見つかりません")
    if unit_id is not None:
        unit = db.get(Unit, unit_id)
        if unit is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "単元が見つかりません")
        if unit.subject_id != subject_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "単元と教科の組み合わせが正しくありません")


def _get_conversation(db: Session, conversation_id: int) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会話が見つかりません")
    return conv


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    subject_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Conversation).order_by(Conversation.updated_at.desc()).limit(limit)
    if subject_id is not None:
        stmt = stmt.where(Conversation.subject_id == subject_id)
    return db.scalars(stmt).all()


@router.post("/conversations", response_model=ConversationDetail, status_code=status.HTTP_201_CREATED)
def create_conversation(body: ConversationCreate, db: Session = Depends(get_db)):
    _validate_topic(db, body.subject_id, body.unit_id)
    conv = Conversation(**body.model_dump())
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: int, db: Session = Depends(get_db)):
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id)
    )
    conv = db.scalars(stmt).first()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会話が見つかりません")
    return conv


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
def rename_conversation(conversation_id: int, body: ConversationUpdate, db: Session = Depends(get_db)):
    conv = _get_conversation(db, conversation_id)
    conv.title = body.title.strip()
    db.commit()
    return conv


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, db: Session = Depends(get_db)):
    db.delete(_get_conversation(db, conversation_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: int,
    body: SendMessage,
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_llm_client),
    retriever: Retriever = Depends(get_retriever),
):
    # ストリーミングを始める前に、入力の誤りはふつうの HTTP エラーとして返す
    _get_conversation(db, conversation_id)
    _validate_topic(db, body.subject_id, body.unit_id)
    if body.mode == "drill":
        if body.action is not None and body.action not in DRILL_ACTIONS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "出題モードでは使えない操作です")
        return StreamingResponse(
            run_drill_turn(
                conversation_id,
                content=body.content,
                action=body.action,
                subject_id=body.subject_id,
                unit_id=body.unit_id,
                llm=llm,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    if body.action and (body.mode != "hint" or body.action in DRILL_ACTIONS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "ヒント操作はヒントモードでのみ使えます")

    req = TurnRequest(
        content=body.content,
        mode=body.mode,
        subject_id=body.subject_id,
        unit_id=body.unit_id,
        action=body.action,
    )
    return StreamingResponse(
        run_turn(conversation_id, req, llm, retriever),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
