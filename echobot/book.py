"""The appointment book: one SQLite file, free times worked out from hours and what is taken."""

from __future__ import annotations

import sqlite3
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Config, Service

MAX_OPEN = 3      # appointments one person can hold at a time

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, service TEXT NOT NULL, start INTEGER NOT NULL, finish INTEGER NOT NULL,
    name TEXT NOT NULL, phone TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS by_start ON bookings (start);
CREATE TABLE IF NOT EXISTS closed (day TEXT PRIMARY KEY);
"""


class Book:
    def __init__(self, path: Path | str, config: Config):
        self.c, self.lock = config, threading.RLock()
        if str(path) != ":memory:":
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.touch(mode=0o600, exist_ok=True)     # names and phone numbers
            path.chmod(0o600)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.executescript(SCHEMA)

    def at(self, stamp: int) -> datetime:
        return datetime.fromtimestamp(stamp, self.c.zone)

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def is_closed(self, day: date) -> bool:
        return not self.c.hours.get(day.weekday()) or bool(self.rows("SELECT 1 FROM closed WHERE day = ?", day.isoformat()))

    def free(self, service: Service, day: date, now: datetime) -> list[datetime]:
        if self.is_closed(day) or not 0 <= (day - now.date()).days <= self.c.days_ahead:
            return []
        midnight = datetime(day.year, day.month, day.day, tzinfo=self.c.zone)
        low = int(midnight.timestamp())
        taken = self.rows("SELECT start, finish FROM bookings WHERE finish > ? AND start < ?", low, low + 2 * 86400)
        first = now.timestamp() + self.c.notice_minutes * 60
        out = []
        for a, b in self.c.hours[day.weekday()]:
            for m in range(a, b - service.minutes + 1, self.c.step):
                t = midnight.replace(hour=m // 60, minute=m % 60)      # wall clock, so a clock change moves nothing
                start = int(t.timestamp())
                if start >= first and not any(x["start"] < start + service.minutes * 60 and x["finish"] > start for x in taken):
                    out.append(t)
        return out

    def days(self, service: Service, now: datetime) -> list[date]:
        days = (now.date() + timedelta(days=n) for n in range(self.c.days_ahead + 1))
        return [d for d in days if self.free(service, d, now)]

    def add(self, chat: int, service: Service, start: datetime, name: str, phone: str, now: datetime) -> str:
        """"" when booked, else why not: "taken" or "many". Checked and written in one step."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if start not in self.free(service, start.date(), now):
                return "taken"
            if len(self.mine(chat, now)) >= MAX_OPEN:
                return "many"
            stamp = int(start.timestamp())
            self.db.execute("INSERT INTO bookings (chat, service, start, finish, name, phone) VALUES (?, ?, ?, ?, ?, ?)",
                            (chat, service.name, stamp, stamp + service.minutes * 60, name, phone))
            return ""

    def mine(self, chat: int, now: datetime) -> list[dict]:
        return self.rows("SELECT * FROM bookings WHERE chat = ? AND start > ? ORDER BY start", chat, int(now.timestamp()))

    def cancel(self, chat: int, booking: int, now: datetime) -> dict | None:
        """Only your own, and only before it starts."""
        with self.lock, self.db:
            found = [b for b in self.mine(chat, now) if b["id"] == booking]
            if found:
                self.db.execute("DELETE FROM bookings WHERE id = ?", (booking,))
            return found[0] if found else None

    def on(self, day: date) -> list[dict]:
        low = datetime(day.year, day.month, day.day, tzinfo=self.c.zone)
        high = low + timedelta(days=1)
        return self.rows("SELECT * FROM bookings WHERE start >= ? AND start < ? ORDER BY start", int(low.timestamp()), int(high.timestamp()))

    def close_day(self, day: date, closed: bool) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO closed VALUES (?)" if closed else "DELETE FROM closed WHERE day = ?", (day.isoformat(),))

    def due_reminders(self, now: datetime) -> list[dict]:
        """Everything in the next 24 hours, once. Marked first: a crash may lose a reminder, never repeat one."""
        stamp = int(now.timestamp())
        with self.lock, self.db:
            found = self.rows("SELECT * FROM bookings WHERE reminded = 0 AND start > ? AND start <= ? ORDER BY start", stamp, stamp + 86400)
            self.db.executemany("UPDATE bookings SET reminded = 1 WHERE id = ?", [(b["id"],) for b in found])
        # booked less than a day ahead: the confirmation was the reminder
        return [b for b in found if b["start"] - stamp > 20 * 3600]

    def forget_old(self, now: datetime) -> int:
        with self.lock, self.db:
            return self.db.execute("DELETE FROM bookings WHERE finish < ?", (int(now.timestamp()) - self.c.keep_days * 86400,)).rowcount
