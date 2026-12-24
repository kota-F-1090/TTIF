"""評価結果を学習者データ（理解度・苦手分野）に反映する。"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MasteryEvent, Unit, WeakPoint
from app.services.tutor.evaluation import Evaluation

# 1回の評価が理解度に与える影響の大きさ。
# 新しい理解度 = 現在の理解度 × (1 - 重み) + 今回のスコア × 重み
SOURCE_WEIGHTS = {"teach": 0.4, "review": 0.3, "drill": 0.4}
# 似た苦手を同じものとみなす文字列の類似度（0〜1）
SIMILARITY_THRESHOLD = 0.6
# 苦手を「解決済み」にしてよい最低スコア
RESOLVE_MIN_SCORE = 70


@dataclass
class ApplyResult:
    recorded: bool = False
    note: str | None = None  # 記録されなかった理由など、画面に出す補足
    mastery_before: float | None = None
    mastery_after: float | None = None
    new_weak_points: list[str] = field(default_factory=list)
    repeated_weak_points: list[str] = field(default_factory=list)
    resolved_weak_points: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def next_mastery(current: float | None, score: float, weight: float) -> float:
    if current is None:
        # 初めての評価：1回だけで極端な値にならないよう、中央(50)に少し寄せる
        return round(50 + (score - 50) * 0.8, 1)
    return round(current * (1 - weight) + score * weight, 1)


def _similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, a, b).ratio() >= SIMILARITY_THRESHOLD


def apply_evaluation(
    db: Session,
    ev: Evaluation,
    *,
    source: str,
    subject_id: int | None,
    unit_id: int | None,
    message_id: int | None,
) -> ApplyResult:
    result = ApplyResult()
    if not ev.evaluable:
        result.note = "評価できる説明ではなかったため、理解度は記録していません。"
        return result
    if subject_id is None:
        result.note = "教科を選ぶと、理解度と苦手分野が記録されます。"
        return result

    low_confidence = ev.confidence == "low"
    now = datetime.now(timezone.utc)

    # ---- 理解度（単元が選ばれているときだけ） ----
    unit = db.get(Unit, unit_id) if unit_id is not None else None
    if unit is not None:
        weight = SOURCE_WEIGHTS[source] * (0.5 if low_confidence else 1.0)
        result.mastery_before = unit.mastery
        unit.mastery = next_mastery(unit.mastery, ev.score, weight)
        result.mastery_after = unit.mastery
        db.add(
            MasteryEvent(
                unit_id=unit.id,
                source=source,
                score=ev.score,
                mastery_after=unit.mastery,
                confidence=ev.confidence,
                message_id=message_id,
            )
        )
    else:
        result.note = "単元も選ぶと、単元ごとの理解度が記録されます。"

    # ---- 苦手分野（AIの評価に自信がないときは記録しない） ----
    if low_confidence:
        result.note = "AIの評価の確かさが低いため、苦手分野は記録していません。"
    else:
        existing = list(
            db.scalars(
                select(WeakPoint).where(
                    WeakPoint.subject_id == subject_id,
                    WeakPoint.unit_id.is_(None) if unit_id is None else WeakPoint.unit_id == unit_id,
                    WeakPoint.status == "open",
                )
            )
        )
        _record_weak_points(
            db, existing, ev.misconceptions, result,
            subject_id=subject_id, unit_id=unit.id if unit else None,
            source=source, message_id=message_id, now=now,
        )

        if ev.score >= RESOLVE_MIN_SCORE and ev.resolved_weak_point_ids:
            for wp in db.scalars(select(WeakPoint).where(WeakPoint.id.in_(ev.resolved_weak_point_ids))):
                if wp.subject_id == subject_id and wp.status == "open":
                    wp.status = "resolved"
                    wp.resolved_at = now
                    result.resolved_weak_points.append(wp.description)

    db.commit()
    result.recorded = True
    return result


def _record_weak_points(
    db: Session,
    existing: list[WeakPoint],
    texts: list[str],
    result: ApplyResult,
    *,
    subject_id: int,
    unit_id: int | None,
    source: str,
    message_id: int | None,
    now: datetime,
) -> None:
    """苦手を記録する。似た苦手がすでにあれば、新しく作らず回数を増やす。"""
    for text in texts:
        match = next((w for w in existing if _similar(w.description, text)), None)
        if match:
            match.times_seen += 1
            match.updated_at = now
            result.repeated_weak_points.append(match.description)
        else:
            wp = WeakPoint(
                subject_id=subject_id,
                unit_id=unit_id,
                description=text,
                source=source,
                source_message_id=message_id,
            )
            db.add(wp)
            existing.append(wp)
            result.new_weak_points.append(text)


def apply_drill_result(
    db: Session,
    *,
    score: float,
    weight: float,
    weaknesses: list[str],
    subject_id: int | None,
    unit_id: int | None,
    message_id: int | None,
) -> ApplyResult:
    """出題モードで1問終わったときの点数(0〜100)を、単元の理解度と苦手分野に反映する。

    weight は採点の確からしさ(1.0=高 〜 0.4=低)。低いほど理解度への影響を小さくする。
    """
    result = ApplyResult()
    if subject_id is None:
        result.note = "教科を選ぶと、理解度と苦手分野が記録されます。"
        return result
    now = datetime.now(timezone.utc)
    low_confidence = weight < 0.5

    unit = db.get(Unit, unit_id) if unit_id is not None else None
    if unit is not None:
        result.mastery_before = unit.mastery
        unit.mastery = next_mastery(unit.mastery, score, SOURCE_WEIGHTS["drill"] * weight)
        result.mastery_after = unit.mastery
        db.add(
            MasteryEvent(
                unit_id=unit.id,
                source="drill",
                score=score,
                mastery_after=unit.mastery,
                confidence="low" if low_confidence else ("high" if weight >= 1.0 else "medium"),
                message_id=message_id,
            )
        )
    else:
        result.note = "単元も選ぶと、単元ごとの理解度が記録されます。"

    if weaknesses and low_confidence:
        result.note = "採点の確かさが低いため、苦手分野は記録していません。"
    elif weaknesses:
        existing = list(
            db.scalars(
                select(WeakPoint).where(
                    WeakPoint.subject_id == subject_id,
                    WeakPoint.unit_id.is_(None) if unit is None else WeakPoint.unit_id == unit.id,
                    WeakPoint.status == "open",
                )
            )
        )
        _record_weak_points(
            db, existing, weaknesses, result,
            subject_id=subject_id, unit_id=unit.id if unit else None,
            source="drill", message_id=message_id, now=now,
        )

    db.commit()
    result.recorded = True
    return result
