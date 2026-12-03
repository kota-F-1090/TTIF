"""勉強の記録（タイマー）と集計 API の入出力の型。"""

from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import UTCDateTime
from app.schemas.schedule import PlanTaskOut

MAX_SESSION = timedelta(hours=12)


class StudySessionCreate(BaseModel):
    subject_id: int | None = None
    plan_task_id: int | None = None
    started_at: datetime
    ended_at: datetime
    planned_seconds: int = Field(ge=0, le=6 * 3600)
    actual_seconds: int = Field(ge=60, le=12 * 3600)  # 1分未満は記録しない
    complete_task: bool = False  # 予定から始めたとき、その予定を完了にするか
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _check_times(self):
        if self.started_at.tzinfo is None or self.ended_at.tzinfo is None:
            raise ValueError("時刻にはタイムゾーンを付けてください")
        span = self.ended_at - self.started_at
        if span <= timedelta(0):
            raise ValueError("終了時刻が開始時刻より前になっています")
        if span > MAX_SESSION:
            raise ValueError("1回の記録は12時間までです")
        # 一時停止を除いた時間は、開始〜終了の長さを超えない（1分の誤差は許す）
        if self.actual_seconds > span.total_seconds() + 60:
            raise ValueError("勉強時間が開始〜終了の長さを超えています")
        return self


class StudySessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int | None
    plan_task_id: int | None
    started_at: UTCDateTime
    ended_at: UTCDateTime
    study_date: date
    planned_seconds: int
    actual_seconds: int
    note: str


class StudySessionSaved(BaseModel):
    session: StudySessionOut
    task: PlanTaskOut | None  # 予定の実績に反映したときは、更新後の予定


class SubjectMinutes(BaseModel):
    subject_id: int | None  # None は「教科なし」（教科を選ばなかった・削除した）
    minutes: int


class DayStat(BaseModel):
    date: date
    total_minutes: int
    subjects: list[SubjectMinutes]


class WeekStat(BaseModel):
    week_start: date  # 月曜日
    total_minutes: int
    subjects: list[SubjectMinutes]


class SubjectStat(SubjectMinutes):
    sessions: int


class StudySummary(BaseModel):
    today_minutes: int
    week_minutes: int  # 今週（月曜から）
    streak_days: int  # 今日（または昨日）まで続けて勉強した日数
    total_minutes: int
    session_count: int
    today_subjects: list[SubjectMinutes]
