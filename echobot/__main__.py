"""Command line: python -m echobot echo.toml chat | run | check | ics"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .book import Book
from .calendar import ics
from .config import ConfigError, load
from .talk import Talk
from .telegram import Telegram, TelegramError, run


def chat(talk: Talk) -> None:
    """The same conversation in the terminal: no token, no network, nothing kept."""
    print("Type a message, or the number of a button. Ctrl+D ends.\n")
    said, buttons = "/start", []
    while True:
        for r in talk.hear(1, "you", said, datetime.now(timezone.utc)):
            if r.chat != 1:
                print(f"  [to the owner] {r.text}\n")
                continue
            buttons = [b for row in r.buttons for b in row]
            print(r.text + (f"  [file: {r.file[0]}]" if r.file else ""))
            print("  " + "  ".join(f"[{i}] {b}" for i, b in enumerate(buttons, 1)) + "\n")
        try:
            said = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if said.isascii() and said.isdigit() and 1 <= int(said) <= len(buttons):
            said = buttons[int(said) - 1]
            print(f"  ({said})")


def write_private(path: Path, data: bytes) -> None:
    """Names and phone numbers: only you can read it, also when the file was there before."""
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(data)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="echobot", description="A Telegram bot that answers questions and books appointments")
    p.add_argument("config", type=Path, help="the business, e.g. example.toml")
    p.add_argument("command", choices=("chat", "run", "check", "ics"),
                   help="try it here, run it on Telegram, check the file, or write the coming bookings as a calendar file")
    p.add_argument("--db", type=Path, default=Path("echo.db"), help="the appointment book (default: echo.db)")
    p.add_argument("--out", type=Path, default=Path("bookings.ics"), help="where ics writes (default: bookings.ics)")
    p.add_argument("--version", action="version", version=f"echobot {__version__}")
    a = p.parse_args(argv)
    try:
        config = load(a.config)
        if a.command == "check":
            print(f"{config.name}: {len(config.services)} services, {len(config.faq)} answers, {len(config.owners)} owners. The file is fine.")
        elif a.command == "ics":
            if not a.db.is_file():
                raise ConfigError(f"{a.db}: there is no appointment book here (use --db)")
            now = datetime.now(config.zone)
            found = Book(a.db, config).coming(now)
            write_private(a.out, ics(config.name, found, now))
            print(f"{len(found)} bookings written to {a.out}")
        elif a.command == "chat":
            chat(Talk(config, Book(":memory:", config)))
        else:
            bot = Telegram(os.environ.get("ECHO_TOKEN", ""))
            me = bot.call("getMe") or {}
            print(f"@{me.get('username')} is answering for {config.name}. Ctrl+C stops it.", flush=True)
            run(bot, Talk(config, Book(a.db, config)), log=lambda t: print(t, file=sys.stderr, flush=True))
    except (ConfigError, TelegramError, OSError) as exc:
        print(f"echobot: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
