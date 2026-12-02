"""SQLite persistence with short-lived connections and indexed history reads."""

import sqlite3
from contextlib import closing
from pathlib import Path
from collections.abc import Sequence

from .models import CheckResult, TargetStatus


class SQLiteStorage:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection, connection:
            connection.execute("PRAGMA journal_mode=WAL").fetchone()
            connection.execute("""
                CREATE TABLE IF NOT EXISTS checks (
                    id INTEGER PRIMARY KEY,
                    url TEXT NOT NULL,
                    status_code INTEGER,
                    response_time_ms REAL NOT NULL CHECK (response_time_ms >= 0),
                    checked_at TEXT NOT NULL,
                    error TEXT,
                    CHECK ((status_code IS NOT NULL AND error IS NULL)
                        OR (status_code IS NULL AND error IS NOT NULL AND error IN ('timeout', 'network_error')))
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS idx_checks_url_id ON checks(url, id DESC)")

    def save_batch(self, results: Sequence[CheckResult]) -> None:
        """Commit a complete round atomically, or roll back on failure."""
        with closing(self._connect()) as connection, connection:
            connection.executemany(
                """INSERT INTO checks (url, status_code, response_time_ms, checked_at, error)
                   VALUES (?, ?, ?, ?, ?)""",
                [(r.url, r.status_code, r.response_time_ms, r.checked_at, r.error) for r in results],
            )

    def recent(self, urls: Sequence[str], limit: int) -> list[TargetStatus]:
        """Return up to limit checks per configured URL, newest inserted first."""
        targets = []
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN")  # One consistent snapshot across all URLs.
            for url in urls:
                rows = connection.execute(
                    """SELECT url, status_code, response_time_ms, checked_at, error
                       FROM checks WHERE url = ? ORDER BY id DESC LIMIT ?""",
                    (url, limit),
                ).fetchall()
                targets.append(TargetStatus(url=url, checks=[CheckResult(**dict(row)) for row in rows]))
        return targets
