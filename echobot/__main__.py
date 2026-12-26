"""Command line: python -m echobot echo.toml chat | run | check"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .book import Book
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
            print(r.text)
            print("  " + "  ".join(f"[{i}] {b}" for i, b in enumerate(buttons, 1)) + "\n")
        try:
            said = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if said.isascii() and said.isdigit() and 1 <= int(said) <= len(buttons):
            said = buttons[int(said) - 1]
            print(f"  ({said})")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="echobot", description="A Telegram bot that answers questions and books appointments")
    p.add_argument("config", type=Path, help="the business, e.g. example.toml")
    p.add_argument("command", choices=("chat", "run", "check"), help="try it here, run it on Telegram, or check the file")
    p.add_argument("--db", type=Path, default=Path("echo.db"), help="the appointment book (default: echo.db)")
    p.add_argument("--version", action="version", version=f"echobot {__version__}")
    a = p.parse_args(argv)
    try:
        config = load(a.config)
        if a.command == "check":
            print(f"{config.name}: {len(config.services)} services, {len(config.faq)} answers, {len(config.owners)} owners. The file is fine.")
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
