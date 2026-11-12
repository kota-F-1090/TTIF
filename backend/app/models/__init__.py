"""テーブル定義をまとめて読み込む。新しいテーブルを作ったらここに追加する。"""

from app.models.app_setting import AppSetting
from app.models.base import Base
from app.models.subject import Subject, Unit

__all__ = ["AppSetting", "Base", "Subject", "Unit"]
