"""The business in one TOML file: hours, services, questions. The bot token never goes in it."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class ConfigError(ValueError):
    pass


@dataclass
class Service:
    name: str
    minutes: int
    price: str = ""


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
    hours = data.get("hours", {})
    if not isinstance(hours, dict) or set(hours) - set(DAYS):
        raise ConfigError("hours: use " + ", ".join(DAYS))
    c.hours = {DAYS.index(k): _spans(v, f"hours.{k}") for k, v in hours.items()}
    services, faq = data.get("services", []), data.get("faq", [])
    if not all(isinstance(x, list) and all(isinstance(e, dict) for e in x) for x in (services, faq)):
        raise ConfigError("services and faq are written as [[services]] and [[faq]]")
    for s in services:
        c.services.append(Service(_text(s.get("name"), "services.name", 50), _whole(s.get("minutes"), "services.minutes", 5, 600),
                                  str(s.get("price", ""))[:30]))
    if len({s.name.casefold() for s in c.services}) != len(c.services):
        raise ConfigError("services: two of them have the same name")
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
