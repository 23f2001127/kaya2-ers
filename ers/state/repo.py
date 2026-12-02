"""Typed repository over the state store (T1.8)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

import orjson
from pydantic import BaseModel

from ers.state.db import connect

M = TypeVar("M", bound=BaseModel)

KINDS = frozenset({
    "projects", "items", "activities", "documents", "promise_events", "vendor_posteriors", "beliefs", "runs",
    "recommendations", "review_tasks", "review_resolutions", "actions", "commitments", "vendors", "meta", "snapshots",
})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _dumps(obj) -> str:
    if isinstance(obj, BaseModel):
        return obj.model_dump_json()
    return orjson.dumps(obj, option=orjson.OPT_SORT_KEYS | orjson.OPT_SERIALIZE_NUMPY, default=str).decode()


class Repo:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self.conn: sqlite3.Connection = connect(path)
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- entities
    def put(self, kind: str, project_id: str, entity_id: str, obj: BaseModel | dict) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown entity kind {kind!r}")
        with self._lock:
            self.conn.execute(
                "INSERT INTO entities(kind, project_id, entity_id, body, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(kind, project_id, entity_id) DO UPDATE SET body=excluded.body, "
                "updated_at=excluded.updated_at",
                (kind, project_id, entity_id, _dumps(obj), _now()),
            )

    def put_many(self, kind: str, project_id: str, objs: dict[str, BaseModel | dict]) -> None:
        with self.transaction():
            for eid, obj in objs.items():
                self.put(kind, project_id, eid, obj)

    # ---------------------------------------------------------------- reads
    # One connection is shared by every thread (the API serves requests from a thread pool), so reads take the same
    # lock as writes and fetch eagerly: an interleaved read can otherwise fail or return nothing, and a missing
    # `meta` row would make callers re-initialize a project that exists.
    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.conn.execute(sql, params).fetchone()

    def get(self, kind: str, project_id: str, entity_id: str, model: type[M] | None = None):
        row = self.query_one(
            "SELECT body FROM entities WHERE kind=? AND project_id=? AND entity_id=?", (kind, project_id, entity_id))
        if row is None:
            return None
        return model.model_validate_json(row["body"]) if model else orjson.loads(row["body"])

    def list(self, kind: str, project_id: str, model: type[M] | None = None) -> list:
        rows = self.query("SELECT body FROM entities WHERE kind=? AND project_id=? ORDER BY entity_id",
                          (kind, project_id))
        return [model.model_validate_json(r["body"]) if model else orjson.loads(r["body"]) for r in rows]

    def delete(self, kind: str, project_id: str, entity_id: str) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM entities WHERE kind=? AND project_id=? AND entity_id=?",
                              (kind, project_id, entity_id))

    def count(self, kind: str, project_id: str) -> int:
        return self.query_one("SELECT COUNT(*) FROM entities WHERE kind=? AND project_id=?", (kind, project_id))[0]

    # ---------------------------------------------------------------- idempotency
    def once(self, key: str, project_id: str | None = None, note: str | None = None) -> bool:
        """True the first time `key` is seen, False on every repeat (atomic)."""
        with self._lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO processed_events(key, project_id, processed_at, note) VALUES (?,?,?,?)",
                (key, project_id, _now(), note),
            )
        return cur.rowcount == 1

    def seen(self, key: str) -> bool:
        return self.query_one("SELECT 1 FROM processed_events WHERE key=?", (key,)) is not None

    def processed_count(self, project_id: str, prefix: str = "") -> int:
        return self.query_one("SELECT COUNT(*) FROM processed_events WHERE project_id=? AND key LIKE ?",
                              (project_id, prefix + "%"))[0]

    # ---------------------------------------------------------------- approvals
    def record_approval(self, project_id: str, idempotency_key: str, approval_id: str, action_id: str,
                        body: BaseModel) -> tuple[bool, str]:
        """Insert once. Returns (inserted, stored_body_json); a repeat returns the original record."""
        with self._lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO approvals(idempotency_key, approval_id, project_id, action_id, body, "
                "created_at) VALUES (?,?,?,?,?,?)",
                (idempotency_key, approval_id, project_id, action_id, body.model_dump_json(), _now()),
            )
            stored = self.conn.execute("SELECT body FROM approvals WHERE idempotency_key=?",
                                       (idempotency_key,)).fetchone()["body"]
        return cur.rowcount == 1, stored

    def approvals(self, project_id: str) -> list[dict]:
        rows = self.query("SELECT body FROM approvals WHERE project_id=? ORDER BY created_at", (project_id,))
        return [orjson.loads(r["body"]) for r in rows]

    # ---------------------------------------------------------------- audit
    def audit(self, row: dict) -> None:
        cols = ", ".join(row)
        qs = ", ".join("?" for _ in row)
        with self._lock:
            self.conn.execute(f"INSERT INTO audit_log({cols}) VALUES ({qs})", tuple(row.values()))

    def audit_rows(self, limit: int = 200) -> list[dict]:
        rows = self.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- misc
    def transaction(self) -> _Tx:
        return _Tx(self)

    def reset_project(self, project_id: str) -> None:
        with self.transaction():
            self.conn.execute("DELETE FROM entities WHERE project_id=?", (project_id,))
            self.conn.execute("DELETE FROM processed_events WHERE project_id=?", (project_id,))
            self.conn.execute("DELETE FROM approvals WHERE project_id=?", (project_id,))

    def close(self) -> None:
        self.conn.close()


class _Tx:
    def __init__(self, repo: Repo) -> None:
        self.repo = repo

    def __enter__(self) -> sqlite3.Connection:
        self.repo._lock.acquire()
        self.repo.conn.execute("BEGIN")
        return self.repo.conn

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            self.repo.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.repo._lock.release()
        return False
