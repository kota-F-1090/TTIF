"""テーブル定義をまとめて読み込む。新しいテーブルを作ったらここに追加する。"""

from app.models.app_setting import AppSetting
from app.models.base import Base
from app.models.learner import MasteryEvent, WeakPoint
from app.models.subject import Subject, Unit
from app.models.tutor import Conversation, Message

__all__ = [
    "AppSetting",
    "Base",
    "Conversation",
    "MasteryEvent",
    "Message",
    "Subject",
    "Unit",
    "WeakPoint",
]
