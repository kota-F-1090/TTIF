"""学習者プロフィール：AI に「この学生はどんな状態か」を伝えるための情報。"""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Subject, Unit, WeakPoint

LEVEL_LABELS = {"basic": "初級", "standard": "標準", "advanced": "発展"}

LEVEL_INSTRUCTIONS = {
    "basic": "初級：専門用語は必ずやさしく言い換え、身近な例えを使う。一度に伝えることは少なめにして、一歩ずつ進める。",
    "standard": "標準：教科書レベルの用語を使い、必要に応じて補足する。具体例を1つ添える。",
    "advanced": "発展：理由・背景・応用まで踏み込む。関連する発展的な内容にも触れてよい。",
}

# 自己評価（得意・普通・苦手）から決める、理解度が未測定のときの説明レベル
_RATING_TO_LEVEL = {"weak": "basic", "normal": "standard", "strong": "advanced"}


def explanation_level(mastery: float | None, self_rating: str | None) -> str:
    """理解度（AIの評価）を優先し、未測定なら自己評価から説明レベルを決める。"""
    if mastery is not None:
        if mastery < 40:
            return "basic"
        if mastery < 75:
            return "standard"
        return "advanced"
    return _RATING_TO_LEVEL.get(self_rating or "normal", "standard")


@dataclass
class LearnerProfile:
    subject_id: int | None = None
    subject_name: str | None = None
    unit_id: int | None = None
    unit_name: str | None = None
    mastery: float | None = None
    level: str = "standard"
    weak_points: list[WeakPoint] = field(default_factory=list)

    @property
    def level_label(self) -> str:
        return LEVEL_LABELS[self.level]


def open_weak_points(
    db: Session, subject_id: int, unit_id: int | None, limit: int = 3
) -> list[WeakPoint]:
    """未解決の苦手。単元が決まっていればその単元のもの、なければ教科全体から、よく間違えるもの順。"""
    stmt = select(WeakPoint).where(WeakPoint.subject_id == subject_id, WeakPoint.status == "open")
    if unit_id is not None:
        stmt = stmt.where(WeakPoint.unit_id == unit_id)
    stmt = stmt.order_by(WeakPoint.times_seen.desc(), WeakPoint.updated_at.desc()).limit(limit)
    return list(db.scalars(stmt))


def build_profile(db: Session, subject_id: int | None, unit_id: int | None) -> LearnerProfile:
    profile = LearnerProfile()
    if subject_id is None:
        return profile
    subject = db.get(Subject, subject_id)
    if subject is None:
        return profile
    profile.subject_id, profile.subject_name = subject.id, subject.name

    unit = db.get(Unit, unit_id) if unit_id is not None else None
    if unit is not None and unit.subject_id == subject.id:
        profile.unit_id, profile.unit_name = unit.id, unit.name
        profile.mastery = unit.mastery
        # 単元の自己評価が「普通」のままなら、教科の自己評価を使う
        rating = unit.self_rating if unit.self_rating != "normal" else subject.self_rating
        profile.level = explanation_level(unit.mastery, rating)
    else:
        profile.level = explanation_level(None, subject.self_rating)

    profile.weak_points = open_weak_points(db, subject.id, profile.unit_id)
    return profile
