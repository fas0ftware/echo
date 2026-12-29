"""The business in one TOML file: hours, services, questions. The bot token never goes in it."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .match import fold
from .words import WORDS

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class ConfigError(ValueError):
    pass


@dataclass
class Service:
    name: str
    minutes: int
    price: str = ""


@dataclass
class Staff:
    name: str                      # "" is the business itself, when no staff are listed
    services: tuple = ()           # names; empty means all
    hours: dict = field(default_factory=dict)      # already cut down to the opening hours

    def does(self, service: Service) -> bool:
        return not self.services or service.name in self.services


@dataclass
class Config:
    name: str
    lang: str = "en"
    zone: ZoneInfo = ZoneInfo("UTC")
    owners: tuple = ()
    days_ahead: int = 14
    notice_minutes: int = 60       # nobody can book a slot that starts sooner than this
    step: int = 30
    keep_days: int = 30            # past appointments (a name and a phone number) are deleted after this
    hours: dict = field(default_factory=dict)      # weekday 0-6 -> [(minute, minute)]
    services: list = field(default_factory=list)
    faq: list = field(default_factory=list)        # (questions, answer)
    staff: list = field(default_factory=list)      # never empty after parse()

    def who_does(self, service: Service) -> list[Staff]:
        return [p for p in self.staff if p.does(service)]


def _text(value, what: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ConfigError(f"{what}: a text of 1 to {limit} characters is needed")
    return value.strip()


def _whole(value, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ConfigError(f"{what}: a whole number from {low} to {high} is needed")
    return value


def _spans(value, what: str) -> list[tuple[int, int]]:
    """"09:00-12:30, 13:30-18:00" -> minutes of the day"""
    if not isinstance(value, str):
        raise ConfigError(f'{what}: write it as "09:00-18:00"')
    out: list[tuple[int, int]] = []
    for part in filter(None, (p.strip() for p in value.split(","))):
        m = re.fullmatch(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", part)
        try:
            a, b = (time.fromisoformat(x.zfill(5)) for x in m.groups()) if m else (None, None)
        except ValueError:
            a = b = None
        if a is None or b is None or a >= b or out and a.hour * 60 + a.minute < out[-1][1]:
            raise ConfigError(f'{what}: write it as "09:00-12:30, 13:30-18:00", earliest first')
        out.append((a.hour * 60 + a.minute, b.hour * 60 + b.minute))
    return out


def _overlap(mine: list, business: list) -> list[tuple[int, int]]:
    return [(max(a, x), min(b, y)) for a, b in mine for x, y in business if max(a, x) < min(b, y)]


def _hours(value, what: str) -> dict:
    if not isinstance(value, dict) or set(value) - set(DAYS):
        raise ConfigError(f"{what}: use " + ", ".join(DAYS))
    return {DAYS.index(k): _spans(v, f"{what}.{k}") for k, v in value.items()}


def _staff(people, c: Config) -> list[Staff]:
    if not isinstance(people, list) or not all(isinstance(p, dict) for p in people):
        raise ConfigError("staff is written as [[staff]]")
    if not people:
        return [Staff("", (), c.hours)]
    names, out, seen = {fold(s.name): s.name for s in c.services}, [], {fold(WORDS[c.lang][k]) for k in ("anyone", "back")}
    for p in people:
        name = _text(p.get("name"), "staff.name", 40)
        if fold(name) in seen:
            raise ConfigError(f"staff: the name {name} is used twice, or is one of the buttons")
        seen.add(fold(name))
        does = p.get("services", [])
        if not isinstance(does, list) or not all(isinstance(x, str) and fold(x) in names for x in does):
            raise ConfigError(f"staff.services of {name}: use the names under [[services]]")
        own = _hours(p["hours"], f"staff.hours of {name}") if "hours" in p else c.hours
        out.append(Staff(name, tuple(names[fold(x)] for x in does), {d: _overlap(spans, c.hours.get(d, [])) for d, spans in own.items()}))
    for s in c.services:
        if not any(p.does(s) for p in out):
            raise ConfigError(f"staff: nobody does {s.name}")
    return out


def parse(data: dict) -> Config:
    c = Config(_text(data.get("name"), "name", 80))
    c.lang = data.get("lang", "en")
    if c.lang not in ("en", "tr"):
        raise ConfigError('lang: "en" or "tr"')
    try:
        c.zone = ZoneInfo(_text(data.get("timezone", "UTC"), "timezone", 60))
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ConfigError("timezone: use a name such as Europe/Istanbul") from None
    owners = data.get("owners", [])
    if not isinstance(owners, list) or not all(type(o) is int and o > 0 for o in owners):
        raise ConfigError("owners: a list of Telegram user numbers")
    c.owners = tuple(owners)
    c.days_ahead = _whole(data.get("days_ahead", 14), "days_ahead", 1, 90)
    c.notice_minutes = _whole(data.get("notice_minutes", 60), "notice_minutes", 0, 10080)
    c.step = _whole(data.get("step_minutes", 30), "step_minutes", 5, 240)
    c.keep_days = _whole(data.get("keep_days", 30), "keep_days", 1, 3650)
    c.hours = _hours(data.get("hours", {}), "hours")
    services, faq = data.get("services", []), data.get("faq", [])
    if not all(isinstance(x, list) and all(isinstance(e, dict) for e in x) for x in (services, faq)):
        raise ConfigError("services and faq are written as [[services]] and [[faq]]")
    for s in services:
        c.services.append(Service(_text(s.get("name"), "services.name", 50), _whole(s.get("minutes"), "services.minutes", 5, 600),
                                  str(s.get("price", ""))[:30]))
    if len({s.name.casefold() for s in c.services}) != len(c.services):
        raise ConfigError("services: two of them have the same name")
    c.staff = _staff(data.get("staff", []), c)
    for f in faq:
        asked = f.get("ask")
        if not isinstance(asked, list) or not asked:
            raise ConfigError('faq.ask: a list such as ["where are you", "address"]')
        c.faq.append(([_text(q, "faq.ask", 200) for q in asked], _text(f.get("answer"), "faq.answer", 1500)))
    return c


def load(path: Path) -> Config:
    try:
        return parse(tomllib.loads(path.read_text(encoding="utf-8")))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name}: {exc}") from None
