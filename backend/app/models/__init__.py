"""テーブル定義をまとめて読み込む。新しいテーブルを作ったらここに追加する。"""

from app.models.app_setting import AppSetting
from app.models.base import Base
from app.models.learner import MasteryEvent, WeakPoint
from app.models.schedule import Exam, ExamSubject, PlanTask, ScopeItem
from app.models.study import StudySession
from app.models.subject import Subject, Unit
from app.models.tutor import Conversation, Message

__all__ = [
    "AppSetting",
    "Base",
    "Conversation",
    "Exam",
    "ExamSubject",
    "MasteryEvent",
    "Message",
    "PlanTask",
    "ScopeItem",
    "StudySession",
    "Subject",
    "Unit",
    "WeakPoint",
]
