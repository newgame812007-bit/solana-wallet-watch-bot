"""SQLite storage: who watches which wallet, and the last signature seen."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    chat_id   INTEGER NOT NULL,
    wallet    TEXT    NOT NULL,
    label     TEXT,
    added_at  INTEGER NOT NULL,
    PRIMARY KEY (chat_id, wallet)
);
CREATE TABLE IF NOT EXISTS cursors (
    wallet         TEXT PRIMARY KEY,
    last_signature TEXT
);
CREATE TABLE IF NOT EXISTS users (
    chat_id    INTEGER PRIMARY KEY,
    first_seen INTEGER NOT NULL,
    min_sol    REAL    NOT NULL DEFAULT 0
);
"""


class Store:
    def __init__(self, path: str | Path = "solwatch.db") -> None:
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---- users
    def touch_user(self, chat_id: int) -> bool:
        """Record a user; True if this is the first time we see them."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO users (chat_id, first_seen) VALUES (?, ?)",
            (chat_id, int(time.time())),
        )
        self.db.commit()
        return cur.rowcount == 1

    def user_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def set_min_sol(self, chat_id: int, value: float) -> None:
        self.touch_user(chat_id)
        self.db.execute("UPDATE users SET min_sol = ? WHERE chat_id = ?", (value, chat_id))
        self.db.commit()

    def min_sol(self, chat_id: int) -> float:
        row = self.db.execute("SELECT min_sol FROM users WHERE chat_id = ?", (chat_id,)).fetchone()
        return row[0] if row else 0.0

    # ---- watches
    def add(self, chat_id: int, wallet: str, label: str | None) -> bool:
        cur = self.db.execute(
            "INSERT OR REPLACE INTO watches (chat_id, wallet, label, added_at) VALUES (?, ?, ?, ?)",
            (chat_id, wallet, label, int(time.time())),
        )
        self.db.commit()
        return cur.rowcount == 1

    def remove(self, chat_id: int, wallet: str) -> bool:
        cur = self.db.execute("DELETE FROM watches WHERE chat_id = ? AND wallet = ?", (chat_id, wallet))
        self.db.commit()
        return cur.rowcount > 0

    def list(self, chat_id: int) -> list[tuple[str, str | None]]:
        return self.db.execute(
            "SELECT wallet, label FROM watches WHERE chat_id = ? ORDER BY added_at", (chat_id,)
        ).fetchall()

    def count(self, chat_id: int) -> int:
        return self.db.execute("SELECT COUNT(*) FROM watches WHERE chat_id = ?", (chat_id,)).fetchone()[0]

    def watched_wallets(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT DISTINCT wallet FROM watches ORDER BY wallet")]

    def watchers(self, wallet: str) -> list[tuple[int, str | None]]:
        return self.db.execute("SELECT chat_id, label FROM watches WHERE wallet = ?", (wallet,)).fetchall()

    # ---- cursors
    def cursor(self, wallet: str) -> str | None:
        row = self.db.execute("SELECT last_signature FROM cursors WHERE wallet = ?", (wallet,)).fetchone()
        return row[0] if row else None

    def set_cursor(self, wallet: str, signature: str) -> None:
        self.db.execute(
            "INSERT INTO cursors (wallet, last_signature) VALUES (?, ?) "
            "ON CONFLICT(wallet) DO UPDATE SET last_signature = excluded.last_signature",
            (wallet, signature),
        )
        self.db.commit()
