"""DB の読み書きをまとめた窓口。SQL はこのファイルの外に出さない。"""
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:  # 型ヒント専用(実行時の循環 import を避ける)
    from ..teacher.grading import Attempt
    from ..teacher.problem import Problem
    from ..teacher.scoring import ProblemScore, UnitMastery


def _weakness_from_raw(raw_json: str) -> str:
    """苦手分野の名前は、漏えい検査を通ったものだけを raw_json の "_weakness" に保存している
    (DB の列を増やさないため)。LLM の生の出力("weakness_tag")は使わない。"""
    try:
        tag = json.loads(raw_json).get("_weakness", "")
    except (ValueError, AttributeError):
        return ""
    return tag.strip()[:20] if isinstance(tag, str) else ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Learner:
    id: int
    name: str
    level: str
    style: str


@dataclass(frozen=True)
class StoredMessage:
    id: int
    role: str
    content: str
    mode: str
    created_at: str


@dataclass(frozen=True)
class SessionInfo:
    id: int
    mode: str
    subject: str
    unit: str
    started_at: str
    updated_at: str
    message_count: int
    title: str  # 最初の発言の冒頭


@dataclass(frozen=True)
class Mastery:
    subject: str
    unit: str
    score: float
    attempts: int
    updated_at: str


@dataclass(frozen=True)
class Weakness:
    subject: str
    unit: str
    note: str
    count: int
    last_seen: str


class Repository:
    def __init__(self, conn: sqlite3.Connection, now: Callable[[], str] = _utc_now):
        self.conn = conn
        self.now = now

    # --- 学習者 -------------------------------------------------------
    def get_or_create_learner(self, name: str) -> Learner:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO learners (name, created_at) VALUES (?, ?)", (name, self.now())
            )
        row = self.conn.execute(
            "SELECT id, name, level, style FROM learners WHERE name = ?", (name,)
        ).fetchone()
        return Learner(**dict(row))

    def update_learner(self, learner_id: int, *, level: str | None = None, style: str | None = None) -> Learner:
        with self.conn:
            if level is not None:
                self.conn.execute("UPDATE learners SET level = ? WHERE id = ?", (level, learner_id))
            if style is not None:
                self.conn.execute("UPDATE learners SET style = ? WHERE id = ?", (style, learner_id))
        row = self.conn.execute(
            "SELECT id, name, level, style FROM learners WHERE id = ?", (learner_id,)
        ).fetchone()
        return Learner(**dict(row))

    # --- セッションと会話 ---------------------------------------------
    def create_session(self, learner_id: int, mode: str) -> int:
        now = self.now()
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO sessions (learner_id, mode, started_at, updated_at) VALUES (?, ?, ?, ?)",
                (learner_id, mode, now, now),
            )
        return cur.lastrowid

    def session_belongs_to(self, session_id: int, learner_id: int) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sessions WHERE id = ? AND learner_id = ?", (session_id, learner_id)
        ).fetchone()
        return row is not None

    def latest_session_id(self, learner_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT id FROM sessions WHERE learner_id = ? ORDER BY updated_at DESC, id DESC LIMIT 1",
            (learner_id,),
        ).fetchone()
        return row["id"] if row else None

    def add_turn(self, session_id: int, mode: str, user: str, assistant: str) -> None:
        """学習者の発言と AI の返答を1組で保存する(片方だけ残ることはない)。"""
        now = self.now()
        with self.conn:
            self.conn.executemany(
                "INSERT INTO messages (session_id, role, content, mode, created_at) VALUES (?, ?, ?, ?, ?)",
                [(session_id, "user", user, mode, now), (session_id, "assistant", assistant, mode, now)],
            )
            self.conn.execute(
                "UPDATE sessions SET mode = ?, updated_at = ? WHERE id = ?", (mode, now, session_id)
            )

    def get_messages(self, session_id: int) -> list[StoredMessage]:
        rows = self.conn.execute(
            "SELECT id, role, content, mode, created_at FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        return [StoredMessage(**dict(r)) for r in rows]

    def set_session_topic(self, session_id: int, subject: str, unit: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE sessions SET subject = ?, unit = ? WHERE id = ?", (subject, unit, session_id)
            )

    def get_session_topic(self, session_id: int) -> tuple[str, str] | None:
        row = self.conn.execute("SELECT subject, unit FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None or not row["subject"]:
            return None
        return row["subject"], row["unit"]

    def list_sessions(self, learner_id: int, limit: int = 10) -> list[SessionInfo]:
        rows = self.conn.execute(
            """
            SELECT s.id, s.mode, s.subject, s.unit, s.started_at, s.updated_at,
                   (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count,
                   COALESCE((SELECT substr(m.content, 1, 30) FROM messages m
                             WHERE m.session_id = s.id AND m.role = 'user'
                             ORDER BY m.id LIMIT 1), '') AS title
            FROM sessions s
            WHERE s.learner_id = ?
            ORDER BY s.updated_at DESC, s.id DESC
            LIMIT ?
            """,
            (learner_id, limit),
        ).fetchall()
        return [SessionInfo(**dict(r)) for r in rows]

    # --- 理解度・苦手分野 ---------------------------------------------
    def get_mastery(self, learner_id: int, subject: str | None = None, unit: str | None = None) -> list[Mastery]:
        sql = "SELECT subject, unit, score, attempts, updated_at FROM mastery WHERE learner_id = ?"
        args: list = [learner_id]
        if subject is not None:
            sql += " AND subject = ?"
            args.append(subject)
        if unit is not None:
            sql += " AND unit = ?"
            args.append(unit)
        sql += " ORDER BY score ASC, subject, unit"
        return [Mastery(**dict(r)) for r in self.conn.execute(sql, args).fetchall()]

    def get_weaknesses(self, learner_id: int, limit: int = 5) -> list[Weakness]:
        rows = self.conn.execute(
            """
            SELECT subject, unit, note, count, last_seen FROM weaknesses
            WHERE learner_id = ? ORDER BY count DESC, last_seen DESC LIMIT ?
            """,
            (learner_id, limit),
        ).fetchall()
        return [Weakness(**dict(r)) for r in rows]

    def save_assessment(
        self,
        *,
        learner_id: int,
        session_id: int,
        subject: str,
        unit: str,
        score: float,
        new_mastery_score: float,
        weaknesses: list[str],
        rationale: str,
        raw_json: str,
        method: str = "item_ratio_v1",
    ) -> None:
        """会話全体の評価(/eval、旧方式の系統)を1件保存し、理解度と苦手分野を同じトランザクションで更新する。"""
        now = self.now()
        with self.conn:
            self.conn.execute(
                """INSERT INTO assessments (session_id, subject, unit, score, rationale, raw_json, created_at, method)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (session_id, subject, unit, score, rationale, raw_json, now, method),
            )
            self.conn.execute(
                """INSERT INTO mastery (learner_id, subject, unit, score, attempts, updated_at)
                   VALUES (?, ?, ?, ?, 1, ?)
                   ON CONFLICT (learner_id, subject, unit)
                   DO UPDATE SET score = excluded.score, attempts = attempts + 1,
                                 updated_at = excluded.updated_at""",
                (learner_id, subject, unit, new_mastery_score, now),
            )
            self.conn.executemany(
                """INSERT INTO weaknesses (learner_id, subject, unit, note, last_seen)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (learner_id, subject, unit, note)
                   DO UPDATE SET count = count + 1, last_seen = excluded.last_seen""",
                [(learner_id, subject, unit, note, now) for note in weaknesses],
            )
            self.conn.execute(
                "UPDATE sessions SET subject = ?, unit = ? WHERE id = ?", (subject, unit, session_id)
            )

    # --- 先生モード: 問題と回答(採点方式 v2) ---------------------------
    def create_problem(self, session_id: int, learner_id: int, p: "Problem") -> int:
        with self.conn:
            cur = self.conn.execute(
                """INSERT INTO problems (session_id, learner_id, subject, unit, topic, question, answer,
                       answer_type, numeric_values, key_points, hints, explanation, requires_explanation,
                       difficulty, verified, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (session_id, learner_id, p.subject, p.unit, p.topic, p.question, p.answer, p.answer_type,
                 json.dumps(p.numeric_values), json.dumps(p.key_points, ensure_ascii=False),
                 json.dumps(p.hints, ensure_ascii=False), p.explanation, int(p.requires_explanation),
                 p.difficulty, None if p.verified is None else int(p.verified), self.now()),
            )
            self.conn.execute("UPDATE sessions SET subject = ?, unit = ?, updated_at = ? WHERE id = ?",
                              (p.subject, p.unit, self.now(), session_id))
        return cur.lastrowid

    def add_attempt(self, problem_id: int, a: "Attempt", hints_used: int) -> int:
        """回答を1件保存し、問題のヒント使用数も同じトランザクションで更新する。"""
        with self.conn:
            cur = self.conn.execute(
                """INSERT INTO attempts (problem_id, answer, verdict, confidence, graded_by, explanation_quality,
                       misconception, hints_before, disputed, raw_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (problem_id, a.answer, a.verdict, a.confidence, a.graded_by, a.explanation_quality,
                 a.misconception, a.hints_before, int(a.disputed),
                 json.dumps({**a.raw, "_weakness": a.weakness}, ensure_ascii=False),
                 self.now()),
            )
            self.conn.execute("UPDATE problems SET hints_used = ? WHERE id = ?", (hints_used, problem_id))
        return cur.lastrowid

    def set_hints_used(self, problem_id: int, hints_used: int) -> None:
        with self.conn:
            self.conn.execute("UPDATE problems SET hints_used = ? WHERE id = ?", (hints_used, problem_id))

    def close_problem(self, problem_id: int, status: str, score: "ProblemScore | None", version: str,
                      learner_id: int, weaknesses: list[str]) -> None:
        """問題を終了し、点数と苦手分野を同じトランザクションで保存する。"""
        now = self.now()
        with self.conn:
            self.conn.execute(
                """UPDATE problems SET status = ?, score = ?, weight = ?, scoring_version = ?, closed_at = ?
                   WHERE id = ?""",
                (status, None if score is None else score.score, None if score is None else score.weight,
                 version, now, problem_id),
            )
            row = self.conn.execute("SELECT subject, unit FROM problems WHERE id = ?", (problem_id,)).fetchone()
            self.conn.executemany(
                """INSERT INTO weaknesses (learner_id, subject, unit, note, last_seen) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (learner_id, subject, unit, note)
                   DO UPDATE SET count = count + 1, last_seen = excluded.last_seen""",
                [(learner_id, row["subject"], row["unit"], note[:40], now) for note in weaknesses],
            )

    def rescore_problem(self, problem_id: int, score: "ProblemScore | None") -> None:
        with self.conn:
            self.conn.execute("UPDATE problems SET score = ?, weight = ? WHERE id = ?",
                              (None if score is None else score.score, None if score is None else score.weight,
                               problem_id))

    def set_attempt_disputed(self, attempt_id: int) -> None:
        with self.conn:
            self.conn.execute("UPDATE attempts SET disputed = 1 WHERE id = ?", (attempt_id,))

    def get_attempts(self, problem_id: int) -> list["Attempt"]:
        from ..teacher.grading import Attempt

        rows = self.conn.execute("SELECT * FROM attempts WHERE problem_id = ? ORDER BY id", (problem_id,)).fetchall()
        return [
            Attempt(answer=r["answer"], verdict=r["verdict"], confidence=r["confidence"], graded_by=r["graded_by"],
                    explanation_quality=r["explanation_quality"], misconception=r["misconception"],
                    hints_before=r["hints_before"], disputed=bool(r["disputed"]), id=r["id"],
                    raw=json.loads(r["raw_json"]), weakness=_weakness_from_raw(r["raw_json"]))
            for r in rows
        ]

    def _problem_from_row(self, r: sqlite3.Row) -> "Problem":
        from ..teacher.problem import Problem

        return Problem(
            subject=r["subject"], unit=r["unit"], topic=r["topic"], question=r["question"], answer=r["answer"],
            answer_type=r["answer_type"], numeric_values=json.loads(r["numeric_values"]),
            key_points=json.loads(r["key_points"]), hints=json.loads(r["hints"]), explanation=r["explanation"],
            requires_explanation=bool(r["requires_explanation"]), difficulty=r["difficulty"],
            verified=None if r["verified"] is None else bool(r["verified"]), id=r["id"], status=r["status"],
            hints_used=r["hints_used"], attempts=self.get_attempts(r["id"]),
        )

    def get_problem(self, problem_id: int) -> "Problem | None":
        row = self.conn.execute("SELECT * FROM problems WHERE id = ?", (problem_id,)).fetchone()
        return self._problem_from_row(row) if row else None

    def latest_problem(self, session_id: int) -> "Problem | None":
        row = self.conn.execute("SELECT * FROM problems WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                                (session_id,)).fetchone()
        return self._problem_from_row(row) if row else None

    def session_questions(self, session_id: int) -> list[str]:
        rows = self.conn.execute("SELECT question FROM problems WHERE session_id = ? ORDER BY id",
                                 (session_id,)).fetchall()
        return [r["question"] for r in rows]

    def problem_scores(self, learner_id: int, subject: str, unit: str) -> list["ProblemScore"]:
        from ..teacher.scoring import ProblemScore

        rows = self.conn.execute(
            """SELECT score, weight FROM problems
               WHERE learner_id = ? AND subject = ? AND unit = ? AND score IS NOT NULL
               ORDER BY closed_at, id""",
            (learner_id, subject, unit),
        ).fetchall()
        return [ProblemScore(r["score"], r["weight"]) for r in rows]

    def mastery_v2(self, learner_id: int) -> list["UnitMastery"]:
        """採点方式 v2 の単元別理解度(問題の記録から毎回計算する。低い順)。"""
        from ..teacher.scoring import unit_mastery

        units = self.conn.execute(
            """SELECT DISTINCT subject, unit FROM problems
               WHERE learner_id = ? AND score IS NOT NULL ORDER BY subject, unit""",
            (learner_id,),
        ).fetchall()
        result = [unit_mastery(u["subject"], u["unit"], self.problem_scores(learner_id, u["subject"], u["unit"]))
                  for u in units]
        return sorted((m for m in result if m is not None), key=lambda m: (m.score, m.subject, m.unit))
