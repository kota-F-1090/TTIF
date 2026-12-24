"""SQLite 接続とスキーマ管理。標準ライブラリのみ。

スキーマの版は PRAGMA user_version で管理する。変更するときは MIGRATIONS の末尾に
新しい SQL を足す(既存の要素は書き換えない)。
"""
import sqlite3
from pathlib import Path

MIGRATIONS: list[str] = [
    # --- v1 ---
    """
    CREATE TABLE learners (
        id         INTEGER PRIMARY KEY,
        name       TEXT NOT NULL UNIQUE,
        level      TEXT NOT NULL DEFAULT 'standard',
        style      TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE TABLE sessions (
        id         INTEGER PRIMARY KEY,
        learner_id INTEGER NOT NULL REFERENCES learners(id),
        mode       TEXT NOT NULL,
        subject    TEXT NOT NULL DEFAULT '',
        unit       TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE messages (
        id         INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES sessions(id),
        role       TEXT NOT NULL,
        content    TEXT NOT NULL,
        mode       TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX idx_messages_session ON messages(session_id, id);
    CREATE TABLE mastery (
        learner_id INTEGER NOT NULL REFERENCES learners(id),
        subject    TEXT NOT NULL,
        unit       TEXT NOT NULL,
        score      REAL NOT NULL,
        attempts   INTEGER NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (learner_id, subject, unit)
    );
    CREATE TABLE weaknesses (
        id         INTEGER PRIMARY KEY,
        learner_id INTEGER NOT NULL REFERENCES learners(id),
        subject    TEXT NOT NULL,
        unit       TEXT NOT NULL,
        note       TEXT NOT NULL,
        count      INTEGER NOT NULL DEFAULT 1,
        last_seen  TEXT NOT NULL,
        UNIQUE (learner_id, subject, unit, note)
    );
    CREATE TABLE assessments (
        id         INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES sessions(id),
        subject    TEXT NOT NULL,
        unit       TEXT NOT NULL,
        score      REAL NOT NULL,
        rationale  TEXT NOT NULL,
        raw_json   TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    """,
    # --- v2: 先生モードの問題と回答。既存のデータには触れない(列とテーブルの追加のみ) ---
    """
    ALTER TABLE assessments ADD COLUMN method TEXT NOT NULL DEFAULT 'llm_score_v1';
    CREATE TABLE problems (
        id                   INTEGER PRIMARY KEY,
        session_id           INTEGER NOT NULL REFERENCES sessions(id),
        learner_id           INTEGER NOT NULL REFERENCES learners(id),
        subject              TEXT NOT NULL,
        unit                 TEXT NOT NULL,
        topic                TEXT NOT NULL,
        question             TEXT NOT NULL,
        answer               TEXT NOT NULL,
        answer_type          TEXT NOT NULL,
        numeric_values       TEXT NOT NULL,
        key_points           TEXT NOT NULL,
        hints                TEXT NOT NULL,
        explanation          TEXT NOT NULL,
        requires_explanation INTEGER NOT NULL,
        difficulty           INTEGER NOT NULL,
        verified             INTEGER,
        status               TEXT NOT NULL DEFAULT 'open',
        hints_used           INTEGER NOT NULL DEFAULT 0,
        score                REAL,
        weight               REAL,
        scoring_version      TEXT,
        created_at           TEXT NOT NULL,
        closed_at            TEXT
    );
    CREATE INDEX idx_problems_unit ON problems(learner_id, subject, unit, id);
    CREATE INDEX idx_problems_session ON problems(session_id, id);
    CREATE TABLE attempts (
        id                  INTEGER PRIMARY KEY,
        problem_id          INTEGER NOT NULL REFERENCES problems(id),
        answer              TEXT NOT NULL,
        verdict             TEXT NOT NULL,
        confidence          TEXT NOT NULL,
        graded_by           TEXT NOT NULL,
        explanation_quality INTEGER,
        misconception       TEXT NOT NULL,
        hints_before        INTEGER NOT NULL,
        disputed            INTEGER NOT NULL DEFAULT 0,
        raw_json            TEXT NOT NULL,
        created_at          TEXT NOT NULL
    );
    CREATE INDEX idx_attempts_problem ON attempts(problem_id, id);
    """,
]


def backup(conn: sqlite3.Connection, path: str, version: int) -> str:
    """マイグレーション前に DB を丸ごと複製する。複製先のパスを返す。"""
    dest = Path(f"{path}.bak-v{version}")
    n = 1
    while dest.exists():
        dest = Path(f"{path}.bak-v{version}.{n}")
        n += 1
    target = sqlite3.connect(dest)
    try:
        conn.backup(target)
    finally:
        target.close()
    return str(dest)


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise RuntimeError(
            f"データベースの版 ({version}) がこのプログラム ({len(MIGRATIONS)}) より新しいです。"
        )
    for i in range(version, len(MIGRATIONS)):
        # executescript は暗黙に COMMIT するため、版の更新と同じスクリプトの中に含める
        conn.executescript(f"BEGIN;\n{MIGRATIONS[i]}\nPRAGMA user_version = {i + 1};\nCOMMIT;")


def connect(path: str) -> sqlite3.Connection:
    """DB を開く(なければ作る)。path が ':memory:' ならメモリ上に作る(テスト用)。"""
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if path != ":memory:" and 0 < version < len(MIGRATIONS):
            backup(conn, path, version)  # 既存の学習記録を失わないよう、更新前に複製する
        migrate(conn)
    except Exception:
        conn.close()
        raise
    return conn
