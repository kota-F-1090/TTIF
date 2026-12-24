"""学習スケジュール API の入出力の型。"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import UTCDateTime
from app.schemas.subject import SelfRating

TaskKind = Literal["learn", "practice", "review", "final"]
TaskStatus = Literal["todo", "done", "skipped"]


class ExamSubjectIn(BaseModel):
    subject_id: int
    self_rating: SelfRating = "normal"
    scope_text: str = Field(default="", max_length=3000)  # 1行に1単元


class ExamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    exam_date: date
    daily_minutes: int = Field(ge=15, le=600)
    subjects: list[ExamSubjectIn] = Field(min_length=1, max_length=12)

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v


class ExamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    exam_date: date | None = None
    daily_minutes: int | None = Field(default=None, ge=15, le=600)


class ScopeItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    unit_id: int | None


class ExamSubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    self_rating: SelfRating
    items: list[ScopeItemOut]


class PlanTaskOut(BaseModel):
    id: int
    exam_id: int
    date: date
    order: int
    subject_id: int
    scope_item_id: int | None
    unit_id: int | None
    kind: TaskKind
    title: str
    detail: str
    detail_source: Literal["template", "ai"]
    planned_minutes: int
    actual_minutes: int
    status: TaskStatus
    carried_over: bool  # 遅れて組み直したため、繰り越した予定


class PlanTaskUpdate(BaseModel):
    status: TaskStatus | None = None
    actual_minutes: int | None = Field(default=None, ge=0, le=1440)


class ExamProgress(BaseModel):
    planned_minutes: int  # 予定の合計（繰り越し分を除く）
    done_minutes: int  # 完了した予定の合計
    behind_count: int  # 過去の日で終わっていない予定の数
    behind_minutes: int
    template_days: int  # 今日以降で、まだAIが内容を書いていない日数


class ExamSummary(BaseModel):
    id: int
    name: str
    exam_date: date
    daily_minutes: int
    days_left: int
    progress: ExamProgress


class ExamDetail(ExamSummary):
    warnings: list[str]
    planned_at: UTCDateTime | None
    subjects: list[ExamSubjectOut]
    tasks: list[PlanTaskOut]


class TodayTask(PlanTaskOut):
    exam_name: str
