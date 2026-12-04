"""SQLite persistence for plan history + ratings. Additive tables only."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

try:
    from src.db.repositories.user_repo import DEFAULT_DB_PATH
except Exception:  # pragma: no cover
    DEFAULT_DB_PATH = os.getenv("SQLITE_DB_PATH", "data/ra7al.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_history (
  history_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, plan_id TEXT NOT NULL,
  plan_version TEXT NOT NULL, title TEXT, start_date TEXT,
  plan_json TEXT NOT NULL, requirements_json TEXT, status TEXT NOT NULL,
  approved_at TEXT NOT NULL, UNIQUE(user_id, plan_id, plan_version));
CREATE INDEX IF NOT EXISTS idx_ph_user ON plan_history(user_id, approved_at);
CREATE TABLE IF NOT EXISTS place_ratings (
  rating_id TEXT PRIMARY KEY, history_id TEXT NOT NULL, user_id TEXT NOT NULL,
  day_number INTEGER NOT NULL, activity_idx INTEGER NOT NULL, place_id TEXT,
  place_key TEXT NOT NULL, place_name TEXT, category TEXT, answers_json TEXT NOT NULL,
  overall INTEGER NOT NULL, would_recommend INTEGER NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(history_id, day_number, activity_idx));
CREATE INDEX IF NOT EXISTS idx_pr_user ON place_ratings(user_id, place_key);
CREATE TABLE IF NOT EXISTS rating_drafts (
  user_id TEXT PRIMARY KEY, history_id TEXT NOT NULL, day_number INTEGER NOT NULL,
  activity_idx INTEGER NOT NULL, answers_json TEXT NOT NULL, step INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS preference_suggestions (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, rating_id TEXT, category TEXT NOT NULL,
  value TEXT NOT NULL, polarity TEXT NOT NULL, evidence TEXT,
  status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_ps_user ON preference_suggestions(user_id, status);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id() -> str:
    return uuid.uuid4().hex[:16]


class HistoryRepository:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        d = os.path.dirname(self.db_path)
        if d:
            os.makedirs(d, exist_ok=True)
        with self._connect() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- history ---------------------------------------------------------
    def upsert_history(self, user_id: str, plan_id: str, plan_version: str, title: str,
                       start_date: Optional[str], plan: Dict[str, Any],
                       requirements: Optional[Dict[str, Any]], status: str) -> str:
        """Idempotent. Snapshot is immutable; only status (->booked) and a missing start_date update."""
        with self._connect() as c:
            row = c.execute("SELECT history_id, status, start_date FROM plan_history "
                            "WHERE user_id=? AND plan_id=? AND plan_version=?",
                            (user_id, plan_id, plan_version)).fetchone()
            if row:
                if status == "booked" and row["status"] != "booked":
                    c.execute("UPDATE plan_history SET status='booked' WHERE history_id=?", (row["history_id"],))
                if start_date and not row["start_date"]:
                    c.execute("UPDATE plan_history SET start_date=? WHERE history_id=?",
                              (start_date, row["history_id"]))
                return row["history_id"]
            hid = _id()
            c.execute("INSERT INTO plan_history VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (hid, user_id, plan_id, plan_version, title, start_date,
                       json.dumps(plan, default=str), json.dumps(requirements, default=str) if requirements else None,
                       status, _now()))
            return hid

    def _hist(self, r: sqlite3.Row, full: bool) -> Dict[str, Any]:
        d = {k: r[k] for k in ("history_id", "user_id", "plan_id", "plan_version", "title",
                               "start_date", "status", "approved_at")}
        if full:
            d["plan"] = json.loads(r["plan_json"])
            d["requirements"] = json.loads(r["requirements_json"]) if r["requirements_json"] else None
        return d

    def list_history(self, user_id: str) -> List[Dict[str, Any]]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM plan_history WHERE user_id=? ORDER BY approved_at DESC", (user_id,)).fetchall()
        return [self._hist(r, False) for r in rows]

    def get_history(self, user_id: str, history_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as c:
            r = c.execute("SELECT * FROM plan_history WHERE history_id=? AND user_id=?", (history_id, user_id)).fetchone()
        return self._hist(r, True) if r else None

    def set_start_date(self, user_id: str, history_id: str, start_date: str) -> bool:
        with self._connect() as c:
            cur = c.execute("UPDATE plan_history SET start_date=? WHERE history_id=? AND user_id=?",
                            (start_date, history_id, user_id))
            return cur.rowcount > 0

    # ---- ratings ---------------------------------------------------------
    def upsert_rating(self, user_id: str, history_id: str, day_number: int, activity_idx: int,
                      place_id: Optional[str], place_key: str, place_name: str, category: str,
                      answers: Dict[str, str], overall: int, would_recommend: int) -> str:
        now = _now()
        with self._connect() as c:
            r = c.execute("SELECT rating_id FROM place_ratings WHERE history_id=? AND day_number=? AND activity_idx=?",
                          (history_id, day_number, activity_idx)).fetchone()
            if r:
                c.execute("UPDATE place_ratings SET answers_json=?, overall=?, would_recommend=?, updated_at=? "
                          "WHERE rating_id=?", (json.dumps(answers), overall, would_recommend, now, r["rating_id"]))
                return r["rating_id"]
            rid = _id()
            c.execute("INSERT INTO place_ratings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, history_id, user_id, day_number, activity_idx, place_id, place_key, place_name,
                       category, json.dumps(answers), overall, would_recommend, now, now))
            return rid

    def _rating(self, r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        d["answers"] = json.loads(d.pop("answers_json"))
        return d

    def get_rating(self, user_id: str, history_id: str, day_number: int, activity_idx: int) -> Optional[Dict[str, Any]]:
        with self._connect() as c:
            r = c.execute("SELECT * FROM place_ratings WHERE user_id=? AND history_id=? AND day_number=? AND activity_idx=?",
                          (user_id, history_id, day_number, activity_idx)).fetchone()
        return self._rating(r) if r else None

    def list_ratings(self, user_id: str, history_id: Optional[str] = None) -> List[Dict[str, Any]]:
        q, a = "SELECT * FROM place_ratings WHERE user_id=?", [user_id]
        if history_id:
            q += " AND history_id=?"
            a.append(history_id)
        with self._connect() as c:
            rows = c.execute(q + " ORDER BY day_number, activity_idx", a).fetchall()
        return [self._rating(r) for r in rows]

    def fetch_scores(self, user_id: str) -> List[Dict[str, Any]]:
        with self._connect() as c:
            rows = c.execute("SELECT place_key, category, overall, would_recommend FROM place_ratings WHERE user_id=?",
                             (user_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---- suggestions -----------------------------------------------------
    def add_suggestion(self, user_id: str, rating_id: Optional[str], category: str, value: str,
                       polarity: str, evidence: str) -> Optional[str]:
        with self._connect() as c:
            dup = c.execute("SELECT 1 FROM preference_suggestions WHERE user_id=? AND category=? AND value=? AND polarity=?",
                            (user_id, category, value, polarity)).fetchone()
            if dup:
                return None
            sid = _id()
            c.execute("INSERT INTO preference_suggestions VALUES (?,?,?,?,?,?,?,?,?)",
                      (sid, user_id, rating_id, category, value, polarity, evidence, "pending", _now()))
            return sid

    def list_suggestions(self, user_id: str, status: str = "pending") -> List[Dict[str, Any]]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM preference_suggestions WHERE user_id=? AND status=? ORDER BY created_at",
                             (user_id, status)).fetchall()
        return [dict(r) for r in rows]

    def get_suggestion(self, user_id: str, sid: str) -> Optional[Dict[str, Any]]:
        with self._connect() as c:
            r = c.execute("SELECT * FROM preference_suggestions WHERE id=? AND user_id=?", (sid, user_id)).fetchone()
        return dict(r) if r else None

    def set_suggestion_status(self, user_id: str, sid: str, status: str) -> bool:
        with self._connect() as c:
            return c.execute("UPDATE preference_suggestions SET status=? WHERE id=? AND user_id=? AND status='pending'",
                             (status, sid, user_id)).rowcount > 0

    # ---- chat drafts -----------------------------------------------------
    def save_draft(self, user_id: str, history_id: str, day_number: int, activity_idx: int,
                   answers: Dict[str, str], step: int) -> None:
        with self._connect() as c:
            c.execute("INSERT OR REPLACE INTO rating_drafts VALUES (?,?,?,?,?,?,?)",
                      (user_id, history_id, day_number, activity_idx, json.dumps(answers), step, _now()))

    def get_draft(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as c:
            r = c.execute("SELECT * FROM rating_drafts WHERE user_id=?", (user_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["answers"] = json.loads(d.pop("answers_json"))
        return d

    def clear_draft(self, user_id: str) -> None:
        with self._connect() as c:
            c.execute("DELETE FROM rating_drafts WHERE user_id=?", (user_id,))

    # ---- privacy ---------------------------------------------------------
    def delete_user_data(self, user_id: str) -> None:
        with self._connect() as c:
            for t in ("preference_suggestions", "rating_drafts", "place_ratings", "plan_history"):
                c.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
