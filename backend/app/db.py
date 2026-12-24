"""データベース接続。

SQLAlchemy の「エンジン」（DBへの接続口）と「セッション」（1回分の作業単位）を用意する。
API 1回のリクエストにつきセッションを1つ作り、終わったら必ず閉じる（get_db）。
"""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models.base import Base

settings.data_dir.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{settings.db_path}",
    # FastAPI は複数スレッドから DB を使うので、SQLite の同一スレッド制限を外す
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")  # 外部キー制約を有効化（SQLite は既定で無効）
    cur.execute("PRAGMA journal_mode=WAL")  # 読み書きが同時に起きても待たされにくくする
    cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    # モデルを import してテーブル定義を Base に登録させてから作成する
    import app.models  # noqa: F401

    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
