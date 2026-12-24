"""AI家庭教師 API の入出力の型。"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import UTCDateTime

TutorMode = Literal["question", "explain", "review", "teach", "hint", "drill"]
HintAction = Literal["next_hint", "reveal"]
# 出題モードのボタン操作：ヒント / 解答を見る / 次の問題 / 採点に異議
DrillAction = Literal["hint", "answer", "next", "dispute"]


class ConversationCreate(BaseModel):
    mode: TutorMode = "question"
    subject_id: int | None = None
    unit_id: int | None = None


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    mode: TutorMode
    subject_id: int | None
    unit_id: int | None
    updated_at: UTCDateTime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Literal["user", "assistant"]
    content: str
    mode: TutorMode
    meta: dict[str, Any]
    created_at: UTCDateTime


class ConversationDetail(ConversationSummary):
    summary: str | None
    messages: list[MessageOut]


class SendMessage(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    mode: TutorMode
    subject_id: int | None = None
    unit_id: int | None = None
    action: HintAction | DrillAction | None = None  # ヒント・出題モードのボタン操作

    @field_validator("content", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v
