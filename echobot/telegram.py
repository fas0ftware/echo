"""The wire to Telegram: long polling over https, nothing listens on your side."""

from __future__ import annotations

import http.client
import json
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .talk import Reply, Talk


class TelegramError(Exception):
    def __init__(self, text: str, code: int = 0, wait: int = 0):
        super().__init__(text)
        self.code, self.wait = code, wait


class Telegram:
    def __init__(self, token: str, base: str = "https://api.telegram.org"):
        if not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,100}", token):
            raise TelegramError("ECHO_TOKEN does not look like a bot token (get one from @BotFather)")
        self._url = f"{base}/bot{token}/"      # holds the token: must never appear in an error or a log

    def call(self, method: str, seconds: float = 15, /, **params):
        return self._post(method, json.dumps(params).encode(), "application/json", seconds)

    def _post(self, method: str, body: bytes, kind: str, seconds: float):
        req = urllib.request.Request(self._url + method, body, {"Content-Type": kind})
        try:
            with urllib.request.urlopen(req, timeout=seconds) as r:  # nosec B310 - fixed https address
                data = json.loads(r.read(20_000_000))
        except urllib.error.HTTPError as exc:
            try:
                data = json.loads(exc.read(100_000))
                wait = int(data.get("parameters", {}).get("retry_after", 0))
                said = str(data.get("description", ""))[:200]
            except (ValueError, AttributeError, TypeError):
                wait, said = 0, ""
            raise TelegramError(f"{method}: {exc.code} {said}", exc.code, wait) from None
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise TelegramError(f"{method}: {type(exc).__name__}") from None
        return data.get("result") if isinstance(data, dict) else None

    def send(self, reply: Reply) -> None:
        if reply.file:
            return self._send_file(reply)
        # no parse_mode: what people type is shown as it is, never as formatting
        params = {"chat_id": reply.chat, "text": reply.text[:4000]}
        if reply.buttons:
            params["reply_markup"] = {"keyboard": [[{"text": t} for t in row] for row in reply.buttons], "resize_keyboard": True}
        self.call("sendMessage", **params)

    def _send_file(self, reply: Reply) -> None:
        name, data = reply.file or ("", b"")
        edge = secrets.token_hex(16)
        parts = [f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                 for k, v in (("chat_id", reply.chat), ("caption", reply.text[:1000]))]
        head = f'--{edge}\r\nContent-Disposition: form-data; name="document"; filename="{name}"\r\nContent-Type: text/calendar\r\n\r\n'
        body = b"".join([*parts, head.encode(), data, f"\r\n--{edge}--\r\n".encode()])
        self._post("sendDocument", body, f"multipart/form-data; boundary={edge}", 30)


def message_of(update) -> tuple[int, str, str] | None:
    """(chat, name, text) of a private message from a person; None for all the rest."""
    m = update.get("message") if isinstance(update, dict) else None
    if not isinstance(m, dict) or not isinstance(m.get("chat"), dict) or m["chat"].get("type") != "private":
        return None
    sender = m.get("from") if isinstance(m.get("from"), dict) else {}
    if sender.get("is_bot") or not isinstance(m["chat"].get("id"), int):
        return None
    text = m.get("text")
    return m["chat"]["id"], str(sender.get("first_name", "")), text if isinstance(text, str) else ""


def run(bot: Telegram, talk: Talk, log=print, sleep=time.sleep, clock=lambda: datetime.now(timezone.utc), rounds: int | None = None) -> None:
    offset, trouble = 0, 0

    def deliver(replies):
        for r in replies:
            try:
                bot.send(r)
            except TelegramError as exc:
                if exc.wait:
                    sleep(min(exc.wait, 60))
                    try:
                        bot.send(r)
                        continue
                    except TelegramError as again:
                        exc = again
                log(f"not sent: {exc}")          # e.g. the person blocked the bot; the others still get theirs
    while rounds is None or rounds > 0:
        rounds = None if rounds is None else rounds - 1
        try:
            updates = bot.call("getUpdates", 70, offset=offset, timeout=50, allowed_updates=["message"]) or []
            trouble = 0
        except TelegramError as exc:
            if exc.code in (401, 404):
                raise TelegramError("Telegram refused the token") from None
            trouble += 1
            log(f"waiting: {exc}")
            sleep(max(exc.wait, min(60, 2 ** trouble)))
            continue
        for u in updates:
            offset = max(offset, u.get("update_id", 0) + 1)
            m = message_of(u)
            if m is None:
                continue
            try:
                deliver(talk.hear(*m, clock()))
            except Exception as exc:  # one strange message must not stop the bot for everybody
                log(f"message skipped: {type(exc).__name__}")
        now = clock()
        deliver(talk.reminders(now))
        talk.book.forget_old(now)
