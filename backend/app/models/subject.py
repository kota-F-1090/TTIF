"""教科と単元のテーブル定義。"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow

# 自己評価の値。画面では 得意 / 普通 / 苦手 と表示する
SELF_RATINGS = ("strong", "normal", "weak")


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    color: Mapped[str] = mapped_column(String(20), default="pink")
    self_rating: Mapped[str] = mapped_column(String(10), default="normal")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # 教科を消したら単元も消える（cascade）
    units: Mapped[list["Unit"]] = relationship(
        back_populates="subject",
        cascade="all, delete-orphan",
        order_by="Unit.id",
    )


class Unit(Base):
    __tablename__ = "units"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(50))
    self_rating: Mapped[str] = mapped_column(String(10), default="normal")
    # AI の評価から求めた理解度（0〜100）。まだ測っていなければ None
    mastery: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    subject: Mapped[Subject] = relationship(back_populates="units")
