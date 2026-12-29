"""The conversation: a message in, replies out. Knows nothing about Telegram, so all of it can be tested."""

from __future__ import annotations

import re
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .book import MAX_OPEN, Book
from .calendar import ics
from .config import Config
from .match import answer, fold
from .words import DAY_NAMES, WORDS

PER_MINUTE = 20
REMEMBER = 5000          # conversations kept in memory; the oldest is dropped first


@dataclass
class Reply:
    chat: int
    text: str
    buttons: list = field(default_factory=list)      # rows of button texts
    file: tuple | None = None                        # (name, bytes) to send along


class Talk:
    def __init__(self, config: Config, book: Book):
        self.c, self.book, self.w = config, book, WORDS[config.lang]
        self.open: OrderedDict[int, dict] = OrderedDict()       # chat -> the booking being made
        self.recent: OrderedDict[int, deque] = OrderedDict()    # chat -> times of the last messages
        self.told: set[int] = set()                             # chats that were asked to slow down

    # ---------- words ----------
    def day(self, d) -> str:
        return f"{DAY_NAMES[self.c.lang][d.weekday()]} {d.day:02d}.{d.month:02d}"

    def when(self, t: datetime) -> str:
        return f"{self.day(t)} {t:%H:%M}"

    def menu(self) -> list:
        rows = [[self.w["book"], self.w["mine"]]] if self.c.services else []
        return rows + [[self.w["hours"], self.w["prices"]] if self.c.services else [self.w["hours"]]]

    @staticmethod
    def rows(items: list[str], wide: int) -> list:
        return [items[i:i + wide] for i in range(0, len(items), wide)]

    @staticmethod
    def what(service: str, staff: str) -> str:
        return f"{service} ({staff})" if staff else service

    def about(self, b: dict) -> dict:
        return {"service": self.what(b["service"], b["staff"]), "when": self.when(self.book.at(b["start"])), "who": b["name"], "phone": b["phone"]}

    def tell_owners(self, text: str) -> list[Reply]:
        return [Reply(o, text) for o in self.c.owners]

    # ---------- one message ----------
    def hear(self, chat: int, who: str, text: str, now: datetime) -> list[Reply]:
        now = now.astimezone(self.c.zone)
        times = self.recent.setdefault(chat, deque(maxlen=PER_MINUTE + 1))
        self.recent.move_to_end(chat)
        times.append(now)
        if len(self.recent) > REMEMBER:
            self.told.discard(self.recent.popitem(last=False)[0])
        if len(times) > PER_MINUTE and (now - times[0]).total_seconds() < 60:
            if chat in self.told:
                return []          # said once; quiet until it calms down
            self.told.add(chat)
            return [Reply(chat, self.w["slow"])]
        self.told.discard(chat)
        text = " ".join("".join(c if c.isprintable() else " " for c in text).split())[:500]
        said = fold(text)
        if chat in self.c.owners and said.startswith("/"):
            done = self.owner(chat, said, now)
            if done:
                return done
        if said in ("/start", "/help"):
            self.open.pop(chat, None)
            return [Reply(chat, self.w["hello"].format(name=self.c.name), self.menu())]
        if said == fold(self.w["back"]):
            self.open.pop(chat, None)
            return [Reply(chat, self.w["stopped"], self.menu())]
        if said == fold(self.w["book"]) and self.c.services:
            return self.begin(chat, now)
        for key, fn in (("mine", self.show_mine), ("hours", self.show_hours), ("prices", self.show_prices)):
            if said == fold(self.w[key]):
                self.open.pop(chat, None)
                return fn(chat, now)
        if m := re.fullmatch(re.escape(fold(self.w["cancel"])) + r" #(\d{1,12})\b.*", said):
            return self.cancel(chat, int(m[1]), now)
        if chat in self.open:
            return self.step(chat, text, now)
        found = answer(text, self.c.faq) if text else None
        if found:
            return [Reply(chat, found, self.menu())]
        if not text:
            return [Reply(chat, self.w["unknown_alone"], self.menu())]
        others = [o for o in self.c.owners if o != chat]
        return [Reply(chat, self.w["unknown" if others else "unknown_alone"], self.menu())] + [
            Reply(o, self.w["o_ask"].format(who=who[:60] or self.w["someone"], text=text)) for o in others]

    # ---------- lists ----------
    def show_hours(self, chat, now) -> list[Reply]:
        lines = []
        for i, name in enumerate(DAY_NAMES[self.c.lang]):
            spans = ", ".join(f"{a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}" for a, b in self.c.hours.get(i, []))
            lines.append(f"{name}: {spans or self.w['closed']}")
        return [Reply(chat, "\n".join(lines), self.menu())]

    def show_prices(self, chat, now) -> list[Reply]:
        return [Reply(chat, "\n".join(f"{s.name} ({s.minutes} min){': ' + s.price if s.price else ''}" for s in self.c.services), self.menu())]

    def show_mine(self, chat, now) -> list[Reply]:
        found = self.book.mine(chat, now)
        if not found:
            return [Reply(chat, self.w["none"], self.menu())]
        return [Reply(chat, self.w["list"], [[f"{self.w['cancel']} #{b['id']} {self.what(b['service'], b['staff'])}, {self.when(self.book.at(b['start']))}"] for b in found] + self.menu())]

    def cancel(self, chat, booking, now) -> list[Reply]:
        b = self.book.cancel(chat, booking, now)
        if b is None:
            return self.show_mine(chat, now)
        return [Reply(chat, self.w["cancelled"].format(**self.about(b)), self.menu())] + self.tell_owners(self.w["o_gone"].format(**self.about(b)))

    # ---------- making a booking ----------
    def begin(self, chat, now) -> list[Reply]:
        self.open.pop(chat, None)
        if len(self.book.mine(chat, now)) >= MAX_OPEN:
            return [Reply(chat, self.w["many"].format(n=MAX_OPEN), self.menu())]
        self.open[chat] = {"at": "service"}
        if len(self.open) > REMEMBER:
            self.open.popitem(last=False)
        return [self.ask(chat, now)]

    def ask(self, chat, now, before: str = "") -> Reply:
        s = self.open[chat]
        stop, text, rows = [[self.w["back"]]], "", []
        if s["at"] == "service":
            text, rows = self.w["which"], self.rows([x.name for x in self.c.services], 2)
        elif s["at"] == "staff":
            text, rows = self.w["staff"], [[self.w["anyone"]]] + self.rows([p.name for p in self.c.who_does(s["service"])], 2)
        elif s["at"] == "day":
            days = self.book.days(s["service"], now, s["staff"])
            if not days and s["staff"] and len(self.c.who_does(s["service"])) > 1:
                s["at"] = "staff"
                return self.ask(chat, now, self.w["busy"].format(who=s["staff"]))
            if not days:
                self.open.pop(chat)
                return Reply(chat, self.w["full"], self.menu())
            s["days"] = {self.day(d): d for d in days}
            text, rows = self.w["day"], self.rows(list(s["days"]), 3)
        elif s["at"] == "time":
            s["times"] = {f"{t:%H:%M}": t for t in self.book.free(s["service"], s["day"], now, s["staff"])}
            if not s["times"]:
                s["at"] = "day"
                return self.ask(chat, now, self.w["taken"])
            text, rows = self.w["time"].format(day=self.day(s["day"])), self.rows(list(s["times"]), 4)
        elif s["at"] in ("name", "phone"):
            text = self.w[s["at"]]
        else:
            text = self.w["check"].format(service=self.what(s["service"].name, s["staff"]), when=self.when(s["time"]), who=s["name"], phone=s["phone"])
            rows = [[self.w["yes"]]]
        return Reply(chat, f"{before}\n\n{text}" if before else text, rows + stop)

    def step(self, chat, text, now) -> list[Reply]:
        s = self.open[chat]
        at, said = s["at"], fold(text)
        if at == "service":
            pick = next((x for x in self.c.services if fold(x.name) == said), None)
            following = "day"
            if pick:
                people = self.c.who_does(pick)
                s["staff"] = people[0].name if len(people) == 1 else ""       # "" is anyone
                following = "staff" if len(people) > 1 else "day"
        elif at == "staff":
            names = {fold(p.name): p.name for p in self.c.who_does(s["service"])} | {fold(self.w["anyone"]): ""}
            pick, following = names.get(said), "day"
        elif at == "day":
            pick, following = next((d for k, d in s["days"].items() if fold(k) == said), None), "time"
        elif at == "time":
            pick, following = s["times"].get(text), "name"
        elif at == "name":
            pick, following = (text[:60] if re.search(r"[^\W\d_]", text) and not text.startswith("/") else None), "phone"
        elif at == "phone":
            digits = re.sub(r"[\s()./-]", "", text)
            if not re.fullmatch(r"\+?[0-9]{7,15}", digits):
                return [self.ask(chat, now, self.w["bad_phone"])]
            pick, following = digits, "check"
        else:
            if said != fold(self.w["yes"]):
                return [self.ask(chat, now, self.w["pick"])]
            return self.finish(chat, s, now)
        if pick is None:
            # a question in the middle of a booking gets its answer, and the booking goes on
            return [self.ask(chat, now, (answer(text, self.c.faq) or self.w["pick"]) if at != "name" else "")]
        s[at], s["at"] = pick, following
        return [self.ask(chat, now)]

    def finish(self, chat, s, now) -> list[Reply]:
        problem, person = self.book.add(chat, s["service"], s["time"], s["name"], s["phone"], now, s["staff"])
        if problem == "taken":
            s["at"] = "time"
            return [self.ask(chat, now, self.w["taken"])]
        self.open.pop(chat)
        if problem:
            return [Reply(chat, self.w["many"].format(n=MAX_OPEN), self.menu())]
        facts = {"service": self.what(s["service"].name, person), "when": self.when(s["time"]), "who": s["name"], "phone": s["phone"]}
        return [Reply(chat, self.w["done"].format(**facts), self.menu())] + self.tell_owners(self.w["o_new"].format(**facts))

    # ---------- the owner ----------
    def owner(self, chat, said, now) -> list[Reply]:
        command, _, rest = said.partition(" ")
        if command in ("/today", "/bugun", "/tomorrow", "/yarin"):
            day = now.date() + timedelta(days=command in ("/tomorrow", "/yarin"))
            found = self.book.on(day)
            lines = [f"{self.book.at(b['start']):%H:%M} {self.what(b['service'], b['staff'])}: {b['name']}, {b['phone']}" for b in found]
            return [Reply(chat, "\n".join([self.day(day), *lines]) if lines else self.w["o_none"].format(day=self.day(day)))]
        if command in ("/close", "/kapat", "/open", "/ac"):
            text, _, name = rest.strip().partition(" ")
            person = self.person(name)
            try:
                day = date.fromisoformat(text)
            except ValueError:
                return [self.help(chat)]
            if name and not person:
                return [self.help(chat)]
            shut = command in ("/close", "/kapat")
            if person:
                self.book.set_away(day, person, shut)
                n = sum(b["staff"] == person for b in self.book.on(day))
                return [Reply(chat, self.w["o_away" if shut else "o_back"].format(who=person, day=self.day(day), n=n))]
            self.book.close_day(day, shut)
            return [Reply(chat, self.w["o_closed" if shut else "o_open"].format(day=self.day(day), n=len(self.book.on(day))))]
        if command in ("/calendar", "/takvim"):
            person = self.person(rest)
            if rest.strip() and not person:
                return [self.help(chat)]
            found = self.book.coming(now, person)
            return [Reply(chat, self.w["o_file"].format(n=len(found)), file=("bookings.ics", ics(self.c.name, found, now)) if found else None)]
        return [self.help(chat)] if command in ("/owner", "/yonetim") else []

    def person(self, name: str) -> str:
        return next((p.name for p in self.c.staff if name.strip() and fold(p.name) == fold(name.strip())), "")

    def help(self, chat) -> Reply:
        text, first = self.w["o_help"], self.c.staff[0].name
        return Reply(chat, f"{text}\n{self.w['o_staff'].format(example=text.splitlines()[1] + ' ' + first)}" if first else text)

    def reminders(self, now: datetime) -> list[Reply]:
        return [Reply(b["chat"], self.w["remind"].format(**self.about(b))) for b in self.book.due_reminders(now)]
