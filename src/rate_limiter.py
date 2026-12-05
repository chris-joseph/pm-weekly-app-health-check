"""SQLite-backed sliding-window rate limiter for pipeline refreshes (max 3 per 15 mins)."""

from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RATE_LIMIT_DB = PROJECT_ROOT / "data" / "rate_limits.sqlite"
DEFAULT_EMAIL_RATE_LIMIT_DB = PROJECT_ROOT / "data" / "email_rate_limits.sqlite"

MAX_REFRESHES_PER_WINDOW = 3
WINDOW_SECONDS = 15 * 60  # 15 minutes

MAX_EMAIL_SENDS_PER_WINDOW = 5
EMAIL_WINDOW_SECONDS = 30 * 60  # 30 minutes


@dataclass
class RateLimitStatus:
    allowed: bool
    limit: int
    used: int
    remaining: int
    window_seconds: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """Persistent SQLite sliding-window rate limiter."""

    def __init__(
        self,
        db_path: Path = DEFAULT_RATE_LIMIT_DB,
        max_requests: int = MAX_REFRESHES_PER_WINDOW,
        window_seconds: int = WINDOW_SECONDS,
    ) -> None:
        self.db_path = Path(db_path)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self.db_path), check_same_thread=False)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refresh_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_key TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    thread_id TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_refresh_client_time ON refresh_events (client_key, created_at)"
            )
            conn.commit()

    def _prune_old(self, conn: sqlite3.Connection, now: float) -> None:
        cutoff = now - self.window_seconds
        conn.execute("DELETE FROM refresh_events WHERE created_at <= ?", (cutoff,))

    def peek(self, client_key: str, now: float | None = None) -> RateLimitStatus:
        """Inspect remaining quota without consuming a slot."""
        ts = time.time() if now is None else now
        cutoff = ts - self.window_seconds
        with self._connect() as conn:
            self._prune_old(conn, ts)
            rows = conn.execute(
                "SELECT created_at FROM refresh_events WHERE client_key = ? AND created_at > ? ORDER BY created_at ASC",
                (client_key, cutoff),
            ).fetchall()
            conn.commit()

        used = len(rows)
        remaining = max(0, self.max_requests - used)
        retry_after = 0
        if used >= self.max_requests and rows:
            oldest = float(rows[0][0])
            retry_after = max(1, math.ceil((oldest + self.window_seconds) - ts))

        return RateLimitStatus(
            allowed=used < self.max_requests,
            limit=self.max_requests,
            used=used,
            remaining=remaining,
            window_seconds=self.window_seconds,
            retry_after_seconds=retry_after,
        )

    def consume(self, client_key: str, thread_id: str | None = None, now: float | None = None) -> RateLimitStatus:
        """Attempt to consume one refresh slot; returns RateLimitStatus (allowed=False if full)."""
        ts = time.time() if now is None else now
        cutoff = ts - self.window_seconds
        with self._connect() as conn:
            self._prune_old(conn, ts)
            rows = conn.execute(
                "SELECT created_at FROM refresh_events WHERE client_key = ? AND created_at > ? ORDER BY created_at ASC",
                (client_key, cutoff),
            ).fetchall()
            used = len(rows)
            if used >= self.max_requests:
                oldest = float(rows[0][0])
                retry_after = max(1, math.ceil((oldest + self.window_seconds) - ts))
                conn.commit()
                return RateLimitStatus(
                    allowed=False,
                    limit=self.max_requests,
                    used=used,
                    remaining=0,
                    window_seconds=self.window_seconds,
                    retry_after_seconds=retry_after,
                )

            conn.execute(
                "INSERT INTO refresh_events (client_key, created_at, thread_id) VALUES (?, ?, ?)",
                (client_key, ts, thread_id),
            )
            conn.commit()
            new_used = used + 1
            return RateLimitStatus(
                allowed=True,
                limit=self.max_requests,
                used=new_used,
                remaining=max(0, self.max_requests - new_used),
                window_seconds=self.window_seconds,
                retry_after_seconds=0,
            )

    def latest_thread_id(self) -> str | None:
        """Return the most recently recorded thread_id if available."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT thread_id FROM refresh_events WHERE thread_id IS NOT NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return str(row[0]) if row and row[0] else None

    def set_latest_thread_id(self, client_key: str, thread_id: str) -> None:
        """Attach thread_id to the newest event for fallback display on 429."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM refresh_events WHERE client_key = ? ORDER BY id DESC LIMIT 1",
                (client_key,),
            ).fetchone()
            if row:
                conn.execute("UPDATE refresh_events SET thread_id = ? WHERE id = ?", (thread_id, row[0]))
                conn.commit()
