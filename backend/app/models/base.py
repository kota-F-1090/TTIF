from datetime import datetime, timezone

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """全テーブルの親クラス。"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
