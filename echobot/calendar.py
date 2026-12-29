"""Bookings as an iCalendar file (RFC 5545) that Google, Apple and Outlook calendars import."""

from __future__ import annotations

from datetime import datetime, timezone


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """At most 75 bytes a line; a letter of several bytes is never cut in two."""
    out, size = [], 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 75:
            out.append("\r\n ")
            size = 1
        out.append(ch)
        size += n
    return "".join(out)


def _stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def ics(business: str, bookings: list[dict], now: datetime) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//echobot//bookings//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_escape(business)}"]
    for b in bookings:
        start, finish = (datetime.fromtimestamp(b[k], timezone.utc) for k in ("start", "finish"))
        staff = f" ({b['staff']})" if b["staff"] else ""
        # the same booking keeps its UID, so importing twice updates it; the start is in it because SQLite can reuse an id
        lines += ["BEGIN:VEVENT", f"UID:{b['id']}-{b['start']}@echobot", f"DTSTAMP:{_stamp(now)}", f"DTSTART:{_stamp(start)}", f"DTEND:{_stamp(finish)}",
                  f"SUMMARY:{_escape(b['service'] + staff + ': ' + b['name'])}", f"DESCRIPTION:{_escape(b['phone'])}", "END:VEVENT"]
    return "".join(_fold(x) + "\r\n" for x in [*lines, "END:VCALENDAR"]).encode()
