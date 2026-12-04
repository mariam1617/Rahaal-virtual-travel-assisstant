from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sqlite3
from typing import Optional, Tuple
from uuid import uuid4

from src.db.repositories.user_repo import DEFAULT_DB_PATH
from src.state.plan_version import plan_version
from src.state.schema import GeneratedPlan, TripRequirements

logger = logging.getLogger(__name__)


class PlanRepository:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        dirname = os.path.dirname(self.db_path)
        if dirname:
            os.makedirs(dirname, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id TEXT PRIMARY KEY,
                    owner_key TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    requirements_json TEXT,
                    version TEXT,
                    status TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversation_state (
                    owner_key TEXT PRIMARY KEY,
                    requirements_json TEXT,
                    needs_profiling INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_plans_owner ON plans(owner_key, is_active)"
            )
            conn.commit()

    def save_active(
        self,
        owner_key: str,
        plan: GeneratedPlan,
        requirements: Optional[TripRequirements | dict] = None,
    ) -> None:
        if owner_key.startswith("guest:"):
            self.purge_guests()

        plan_id = plan.plan_id or f"plan_{uuid4().hex[:8]}"
        stored_plan = plan if plan.plan_id else plan.model_copy(update={"plan_id": plan_id})
        plan_json = stored_plan.model_dump_json()
        if isinstance(requirements, TripRequirements):
            requirements_json = requirements.model_dump_json()
        elif isinstance(requirements, dict):
            requirements_json = json.dumps(
                requirements, ensure_ascii=False, sort_keys=True, default=str
            )
        elif requirements is None:
            requirements_json = None
        else:
            raise TypeError("requirements must be TripRequirements, dict, or None")

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE plans SET is_active = 0 WHERE owner_key = ? AND plan_id <> ?",
                (owner_key, plan_id),
            )
            cursor = conn.execute(
                """
                INSERT INTO plans (
                    plan_id, owner_key, plan_json, requirements_json, version, status,
                    is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    plan_json = excluded.plan_json,
                    requirements_json = COALESCE(excluded.requirements_json, plans.requirements_json),
                    version = excluded.version,
                    status = excluded.status,
                    is_active = 1,
                    updated_at = excluded.updated_at
                WHERE plans.owner_key = excluded.owner_key
                """,
                (
                    plan_id,
                    owner_key,
                    plan_json,
                    requirements_json,
                    plan_version(stored_plan),
                    stored_plan.status,
                    now,
                    now,
                ),
            )
            if cursor.rowcount == 0:
                raise ValueError("plan_id is already owned by another user")
            conn.commit()

    def load_active(
        self, owner_key: str
    ) -> Tuple[Optional[GeneratedPlan], Optional[TripRequirements]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT plan_json, requirements_json FROM plans "
                "WHERE owner_key = ? AND is_active = 1 LIMIT 1",
                (owner_key,),
            ).fetchone()
        if row is None:
            return None, None
        try:
            plan = GeneratedPlan.model_validate_json(row["plan_json"])
            requirements = (
                TripRequirements.model_validate_json(row["requirements_json"])
                if row["requirements_json"]
                else None
            )
        except Exception:
            logger.warning("Could not load corrupt active plan", exc_info=True)
            return None, None
        return plan, requirements

    def purge_guests(self, older_than_days: int = 7) -> int:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=older_than_days)
        ).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM plans WHERE owner_key LIKE 'guest:%' AND updated_at < ?",
                (cutoff,),
            )
            conn.commit()
            return cursor.rowcount

    def save_requirements(
        self,
        owner_key: str,
        requirements: TripRequirements | dict,
        *,
        needs_profiling: bool,
    ) -> None:
        if isinstance(requirements, TripRequirements):
            requirements_json = requirements.model_dump_json()
        elif isinstance(requirements, dict):
            requirements_json = json.dumps(
                requirements, ensure_ascii=False, sort_keys=True, default=str
            )
        else:
            raise TypeError("requirements must be TripRequirements or dict")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversation_state (
                    owner_key, requirements_json, needs_profiling, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(owner_key) DO UPDATE SET
                    requirements_json = excluded.requirements_json,
                    needs_profiling = excluded.needs_profiling,
                    updated_at = excluded.updated_at
                """,
                (
                    owner_key,
                    requirements_json,
                    int(needs_profiling),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def load_requirements(
        self, owner_key: str
    ) -> Tuple[Optional[TripRequirements], bool]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT requirements_json, needs_profiling FROM conversation_state "
                "WHERE owner_key = ?",
                (owner_key,),
            ).fetchone()
        if row is None:
            return None, False
        try:
            requirements = TripRequirements.model_validate_json(row["requirements_json"])
        except Exception:
            logger.warning("Could not load corrupt conversation requirements", exc_info=True)
            return None, False
        return requirements, bool(row["needs_profiling"])

    def clear_requirements(self, owner_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM conversation_state WHERE owner_key = ?",
                (owner_key,),
            )
            conn.commit()
