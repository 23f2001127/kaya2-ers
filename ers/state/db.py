"""SQLite connection management (one file, easy to reset)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

_SQL = Path(__file__).with_name("migrations.sql")
_lock = threading.Lock()


def connect(path: str | Path) -> sqlite3.Connection:
    p = str(path)
    if p != ":memory:":
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, check_same_thread=False, isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    with _lock:
        conn.executescript(_SQL.read_text(encoding="utf-8"))
    return conn
