"""学習スケジュール（テスト・範囲・日ごとの予定）のテーブル定義。"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow

# 予定の種類。画面では 学習 / 演習 / 復習 / 直前復習 と表示する
TASK_KINDS = ("learn", "practice", "review", "final")
# 予定の状態。未着手 / 完了 / スキップ
TASK_STATUSES = ("todo", "done", "skipped")


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    exam_date: Mapped[date] = mapped_column(Date)
    daily_minutes: Mapped[int] = mapped_column(Integer)
    # 計画を作ったときの注意（時間不足など）。画面にそのまま出す
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    planned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    subjects: Mapped[list["ExamSubject"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan", order_by="ExamSubject.id"
    )
    tasks: Mapped[list["PlanTask"]] = relationship(
        back_populates="exam",
        cascade="all, delete-orphan",
        order_by=lambda: (PlanTask.date, PlanTask.order),
    )


class ExamSubject(Base):
    """テストごとの教科・範囲・自己評価。"""

    __tablename__ = "exam_subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    scope_text: Mapped[str] = mapped_column(Text, default="")
    self_rating: Mapped[str] = mapped_column(String(10), default="normal")

    exam: Mapped[Exam] = relationship(back_populates="subjects")
    items: Mapped[list["ScopeItem"]] = relationship(
        back_populates="exam_subject", cascade="all, delete-orphan", order_by="ScopeItem.order"
    )


class ScopeItem(Base):
    """範囲を単元ごとに分けたもの。計画の最小単位。"""

    __tablename__ = "scope_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_subject_id: Mapped[int] = mapped_column(
        ForeignKey("exam_subjects.id", ondelete="CASCADE"), index=True
    )
    # 教科の単元と結びつける（AI先生の理解度・苦手を計画に使うため）
    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("units.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(50))
    order: Mapped[int] = mapped_column(Integer, default=0)

    exam_subject: Mapped[ExamSubject] = relationship(back_populates="items")


class PlanTask(Base):
    """日ごとの予定1件。"""

    __tablename__ = "plan_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    order: Mapped[int] = mapped_column(Integer, default=0)  # その日の中での順番
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    scope_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("scope_items.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(80))
    # 具体的な学習内容。最初は定型文で、AI が書き直すと detail_source が "ai" になる
    detail: Mapped[str] = mapped_column(Text, default="")
    detail_source: Mapped[str] = mapped_column(String(10), default="template")
    planned_minutes: Mapped[int] = mapped_column(Integer)
    actual_minutes: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="todo")
    # 計画の材料（どの単元の何分目までか等）。再計画で使う
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    exam: Mapped[Exam] = relationship(back_populates="tasks")
