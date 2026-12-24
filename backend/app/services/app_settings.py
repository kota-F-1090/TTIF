"""設定値の読み書き。"""

from sqlalchemy.orm import Session

from app.config import settings
from app.models import AppSetting


def get_setting(db: Session, key: str, default: str) -> str:
    row = db.get(AppSetting, key)
    return row.value if row else default


def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))
    db.commit()


def get_model(db: Session) -> str:
    """会話（解説の文章）を書くモデル。"""
    return get_setting(db, "model", settings.default_model)


def get_eval_model(db: Session) -> str:
    """先生・添削モードで正誤判定をするモデル。"""
    return get_setting(db, "eval_model", settings.default_eval_model)
