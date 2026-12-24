from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def _as_utc(dt: datetime) -> datetime:
    # SQLite はタイムゾーン情報を保存しないので、読み出した時刻に「UTC」を付け直す。
    # こうしないと画面側（日本時間）で9時間ずれて表示される。
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


UTCDateTime = Annotated[datetime, AfterValidator(_as_utc)]
