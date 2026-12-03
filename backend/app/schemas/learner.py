from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.common import UTCDateTime


class WeakPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    unit_id: int | None
    description: str
    source: str
    times_seen: int
    status: Literal["open", "resolved"]
    created_at: UTCDateTime
    updated_at: UTCDateTime


class WeakPointUpdate(BaseModel):
    status: Literal["open", "resolved"]


class LearnerSummary(BaseModel):
    subject_id: int | None
    unit_id: int | None
    mastery: float | None
    level: Literal["basic", "standard", "advanced"]
    level_label: str
    weak_points: list[WeakPointOut]
