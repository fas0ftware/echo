"""The appointment book: one SQLite file, free times worked out from hours and what is taken."""

from __future__ import annotations

import sqlite3
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Config, Service, Staff

MAX_OPEN = 3      # appointments one person can hold at a time

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, service TEXT NOT NULL, start INTEGER NOT NULL, finish INTEGER NOT NULL,
    name TEXT NOT NULL, phone TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS by_start ON bookings (start);
CREATE TABLE IF NOT EXISTS closed (day TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS away (day TEXT NOT NULL, staff TEXT NOT NULL, PRIMARY KEY (day, staff));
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
            if "staff" not in {r["name"] for r in self.db.execute("PRAGMA table_info(bookings)")}:       # a book from version 0.1
                self.db.execute("ALTER TABLE bookings ADD COLUMN staff TEXT NOT NULL DEFAULT ''")

    def at(self, stamp: int) -> datetime:
        return datetime.fromtimestamp(stamp, self.c.zone)

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def is_closed(self, day: date) -> bool:
        return not self.c.hours.get(day.weekday()) or bool(self.rows("SELECT 1 FROM closed WHERE day = ?", day.isoformat()))

    def free(self, service: Service, day: date, now: datetime, staff: str = "") -> list[datetime]:
        """The times when that person can do it; with no name, when anybody can."""
        return sorted(self._free(service, day, now, staff))

    def _free(self, service: Service, day: date, now: datetime, staff: str) -> dict[datetime, list[Staff]]:
        if self.is_closed(day) or not 0 <= (day - now.date()).days <= self.c.days_ahead:
            return {}
        midnight = datetime(day.year, day.month, day.day, tzinfo=self.c.zone)
        low = int(midnight.timestamp())
        taken = self.rows("SELECT start, finish, staff FROM bookings WHERE finish > ? AND start < ?", low, low + 2 * 86400)
        first = now.timestamp() + self.c.notice_minutes * 60
        away = {r["staff"] for r in self.rows("SELECT staff FROM away WHERE day = ?", day.isoformat())}
        out: dict[datetime, list[Staff]] = {}
        for p in self.c.who_does(service):
            if p.name in away or staff and p.name != staff:
                continue
            # a booking without a name was made before there were staff, or the staff list was removed: it keeps everybody busy
            busy = [x for x in taken if not p.name or x["staff"] in ("", p.name)]
            for a, b in p.hours.get(day.weekday(), []):
                for m in range(a, b - service.minutes + 1, self.c.step):
                    t = midnight.replace(hour=m // 60, minute=m % 60)      # wall clock, so a clock change moves nothing
                    start = int(t.timestamp())
                    if start >= first and not any(x["start"] < start + service.minutes * 60 and x["finish"] > start for x in busy):
                        out.setdefault(t, []).append(p)
        return out

    def days(self, service: Service, now: datetime, staff: str = "") -> list[date]:
        days = (now.date() + timedelta(days=n) for n in range(self.c.days_ahead + 1))
        return [d for d in days if self._free(service, d, now, staff)]

    def add(self, chat: int, service: Service, start: datetime, name: str, phone: str, now: datetime, staff: str = "") -> tuple[str, str]:
        """(problem, who does it): the problem is "", "taken" or "many". Checked and written in one step."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            can = self._free(service, start.date(), now, staff).get(start)
            if not can:
                return "taken", ""
            if len(self.mine(chat, now)) >= MAX_OPEN:
                return "many", ""
            load = [b["staff"] for b in self.on(start.date())]
            person = min(can, key=lambda p: load.count(p.name)).name       # nobody asked for: the one with the emptiest day
            stamp = int(start.timestamp())
            self.db.execute("INSERT INTO bookings (chat, service, start, finish, name, phone, staff) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (chat, service.name, stamp, stamp + service.minutes * 60, name, phone, person))
            return "", person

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

    def set_away(self, day: date, staff: str, away: bool) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO away VALUES (?, ?)" if away else "DELETE FROM away WHERE day = ? AND staff = ?", (day.isoformat(), staff))

    def coming(self, now: datetime, staff: str = "") -> list[dict]:
        """From this morning on, of one person or of all."""
        low = datetime(now.year, now.month, now.day, tzinfo=self.c.zone)
        found = self.rows("SELECT * FROM bookings WHERE start >= ? ORDER BY start", int(low.timestamp()))
        return [b for b in found if not staff or b["staff"] == staff]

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
